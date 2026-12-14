from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from PIL import Image

from app.config import get_config_container_root
from app.models.library import (
    AnimeFranchise,
    ArtworkInfo,
    EpisodeItem,
    ExternalIds,
    LibraryIndex,
    SeasonEntry,
)
from app.services.episode_parser import episode_sort_key, parse_episode_filename

VIDEO_EXTENSIONS = {".mkv", ".mp4", ".avi", ".m4v", ".webm", ".ts", ".mov"}
IGNORED_DIRS = {"cd", "@eadir", "$recycle.bin", "system volume information", ".git", "__pycache__"}
IGNORED_FILES = {"thumbs.db", ".ds_store", "desktop.ini"}
BUCKET_DIR_PATTERN = re.compile(r"^(?:anime[_\-\s]*\d*|bucket[_\-\s]*\d*|collection[_\-\s]*\d*)$", re.IGNORECASE)

_RE_TRAILING_SUFFIX = re.compile(
    r"^(?P<base>.+?)\s+(?P<suffix>Season\s+(?P<snum>\d+)|S(?P<sshort>\d{1,2})|OVAs?|OADs?|Specials?|Movie)$",
    re.IGNORECASE,
)
_RE_TITLE_AND_ALT = re.compile(r"^(?P<primary>.+?)\s*\((?P<alt>[^()]+)\)\s*(?P<tail>.*)$")


@dataclass
class ParsedFolderName:
    primary_title: str
    alternate_title: str | None
    kind: Literal["season", "movie", "ova", "special"]
    season_number: int
    special_subtitle: str | None = None
    unmatched_tail: str | None = None
    base_prefix_raw: str | None = None


def normalize_key(text: str) -> str:
    """Canonical lowercase alphanumeric key for franchise matching."""
    cleaned = text.replace("’", "'").replace("`", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"[^a-z0-9]+", "", cleaned.lower())


def stable_id(prefix: str, value: str) -> str:
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def parse_folder_name(folder_name: str) -> ParsedFolderName:
    """
    Parse structured anime folder names:
    <Primary Title> [(<Alternate Title>)] [<Season N | Sxx | OVA | OAD | Special | Movie>]
    Defaults to Season 1 when no trailing suffix is present.
    """
    name = folder_name.strip()
    kind: Literal["season", "movie", "ova", "special"] = "season"
    season_number = 1
    base = name

    suffix_match = _RE_TRAILING_SUFFIX.match(name)
    if suffix_match:
        base = suffix_match.group("base").strip()
        raw_suffix = suffix_match.group("suffix").strip().lower()
        if suffix_match.group("snum"):
            kind = "season"
            season_number = int(suffix_match.group("snum"))
        elif suffix_match.group("sshort"):
            kind = "season"
            season_number = int(suffix_match.group("sshort"))
        elif raw_suffix.startswith(("ova", "oad")):
            kind = "ova"
            season_number = 90
        elif raw_suffix.startswith("special"):
            kind = "special"
            season_number = 91
        elif raw_suffix == "movie":
            kind = "movie"
            season_number = 95

    alt_match = _RE_TITLE_AND_ALT.match(base)
    if alt_match:
        primary = alt_match.group("primary").strip()
        alt = alt_match.group("alt").strip()
        tail = alt_match.group("tail").strip()
        if tail and not suffix_match:
            # e.g. "Youjo Senki (Saga of Tanya the Evil) Operation Desert Pasta"
            return ParsedFolderName(
                primary_title=f"{primary} {tail}".strip(),
                alternate_title=alt,
                kind="season",
                season_number=1,
                unmatched_tail=tail,
                base_prefix_raw=f"{primary} ({alt})",
            )
        return ParsedFolderName(
            primary_title=primary,
            alternate_title=alt,
            kind=kind,
            season_number=season_number,
        )

    return ParsedFolderName(
        primary_title=base,
        alternate_title=None,
        kind=kind,
        season_number=season_number,
    )


def _format_mtime(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")


def _image_dimensions(path: Path) -> tuple[int, int] | None:
    try:
        with Image.open(path) as img:
            return (int(img.width), int(img.height))
    except Exception:
        return None


def _discover_local_cd_art(season_dir: Path) -> tuple[str | None, str | None]:
    """Read-only lookup of `<season_dir>/cd/` for one poster (.jpg/.jpeg) and one logo (.png)."""
    cd_dir: Path | None = None
    try:
        for child in season_dir.iterdir():
            if child.is_dir() and child.name.lower() == "cd":
                cd_dir = child
                break
    except OSError:
        return (None, None)

    if not cd_dir:
        return (None, None)

    bg_jpg: str | None = None
    logo_png: str | None = None
    for item in sorted(cd_dir.iterdir(), key=lambda p: p.name.lower()):
        if not item.is_file():
            continue
        ext = item.suffix.lower()
        if ext in {".jpg", ".jpeg"} and bg_jpg is None:
            bg_jpg = str(item)
        elif ext == ".png" and logo_png is None:
            logo_png = str(item)
    return (bg_jpg, logo_png)


def _find_cached_art(folder: Path) -> tuple[str | None, str | None]:
    if not folder.exists() or not folder.is_dir():
        return (None, None)
    bg: str | None = None
    logo: str | None = None
    for preferred_bg in ("poster.jpg", "poster.jpeg", "background.jpg"):
        p = folder / preferred_bg
        if p.is_file():
            bg = str(p)
            break
    if bg is None:
        for item in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
            if item.is_file() and item.suffix.lower() in {".jpg", ".jpeg"}:
                bg = str(item)
                break

    preferred_logo = folder / "logo.png"
    if preferred_logo.is_file():
        logo = str(preferred_logo)
    else:
        for item in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
            if item.is_file() and item.suffix.lower() == ".png":
                logo = str(item)
                break
    return (bg, logo)


def resolve_franchise_artwork(
    franchise_id: str,
    local_cd_bg: str | None,
    local_cd_logo: str | None,
    config_root: Path,
) -> ArtworkInfo:
    """
    Resolve artwork according to precedence:
    1. Custom upload (/config/custom_art/<franchise_id>/)
    2. Local <season_folder>/cd/
    3. Fetched cache (/config/artwork/<franchise_id>/)
    """
    custom_bg, custom_logo = _find_cached_art(config_root / "custom_art" / franchise_id)
    fetched_bg, fetched_logo = _find_cached_art(config_root / "artwork" / franchise_id)

    bg_path = custom_bg or local_cd_bg or fetched_bg
    logo_path = custom_logo or local_cd_logo or fetched_logo

    source: Literal[
        "local_cd",
        "fetched_fanart",
        "fetched_tmdb",
        "fetched_anilist",
        "custom_upload",
        "none",
    ] = "none"

    if custom_bg or custom_logo:
        source = "custom_upload"
    elif local_cd_bg or local_cd_logo:
        source = "local_cd"
    elif fetched_bg or fetched_logo:
        meta_path = config_root / "artwork" / franchise_id / "meta.json"
        source = "fetched_fanart"
        if meta_path.is_file():
            try:
                import json

                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                provider = str(meta.get("provider", "")).lower()
                if "tmdb" in provider:
                    source = "fetched_tmdb"
                elif "anilist" in provider:
                    source = "fetched_anilist"
            except Exception:
                pass

    return ArtworkInfo(
        background_jpg=bg_path,
        logo_png=logo_path,
        source=source,
        inherited=False,
        bg_dimensions=_image_dimensions(Path(bg_path)) if bg_path else None,
        logo_dimensions=_image_dimensions(Path(logo_path)) if logo_path else None,
    )


def _has_direct_video_or_cd(directory: Path) -> bool:
    try:
        for entry in directory.iterdir():
            if entry.is_dir() and entry.name.lower() == "cd":
                return True
            if entry.is_file() and entry.suffix.lower() in VIDEO_EXTENSIONS:
                return True
    except OSError:
        return False
    return False


def _is_bucket_dir(directory: Path) -> bool:
    if _has_direct_video_or_cd(directory):
        return False
    if BUCKET_DIR_PATTERN.match(directory.name.strip()):
        return True
    try:
        child_dirs = [
            c for c in directory.iterdir() if c.is_dir() and c.name.lower() not in IGNORED_DIRS
        ]
    except OSError:
        return False
    if len(child_dirs) >= 2:
        media_children = sum(1 for c in child_dirs if _has_direct_video_or_cd(c))
        if media_children >= 2:
            return True
    return False


def _collect_video_files(season_dir: Path) -> list[Path]:
    """Recursively collect video files inside a season folder, skipping ignored dirs like cd/."""
    videos: list[Path] = []
    stack = [season_dir]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir():
                if entry.name.lower() in IGNORED_DIRS:
                    continue
                stack.append(entry)
            elif entry.is_file():
                if entry.name.lower() in IGNORED_FILES:
                    continue
                if entry.suffix.lower() in VIDEO_EXTENSIONS:
                    videos.append(entry)
    return videos


def _detect_missing_episodes(episodes: list[EpisodeItem], kind: str) -> list[int]:
    if kind != "season":
        return []
    regular_ints = sorted(
        {
            int(ep.episode_number)
            for ep in episodes
            if not ep.is_special and ep.episode_number == int(ep.episode_number) and 0 < ep.episode_number < 2000
        }
    )
    if not regular_ints:
        return []
    max_ep = regular_ints[-1]
    present = set(regular_ints)
    return [n for n in range(1, max_ep + 1) if n not in present]


def scan_library(
    container_root: Path,
    config_root: Path | None = None,
    external_ids_by_franchise: dict[str, ExternalIds] | None = None,
) -> LibraryIndex:
    """
    Strictly read-only recursive scan of `container_root`.
    NEVER modifies, deletes, renames, or moves any file or folder in `container_root`.
    """
    cfg_root = config_root or get_config_container_root()
    ext_ids_map = external_ids_by_franchise or {}

    if not container_root.exists() or not container_root.is_dir():
        return LibraryIndex(
            scanned_at=datetime.now(timezone.utc).isoformat(),
            container_root=str(container_root),
        )

    season_targets: list[tuple[str, Path]] = []
    for top_entry in sorted(container_root.iterdir(), key=lambda p: p.name.lower()):
        if not top_entry.is_dir() or top_entry.name.lower() in IGNORED_DIRS:
            continue
        if _is_bucket_dir(top_entry):
            bucket_name = top_entry.name
            for sub in sorted(top_entry.iterdir(), key=lambda p: p.name.lower()):
                if sub.is_dir() and sub.name.lower() not in IGNORED_DIRS:
                    season_targets.append((bucket_name, sub))
        else:
            season_targets.append(("Root", top_entry))

    # Pass 1: parse all folder names to collect known franchise prefixes
    parsed_items: list[tuple[str, Path, ParsedFolderName]] = [
        (bucket, sdir, parse_folder_name(sdir.name)) for bucket, sdir in season_targets
    ]
    known_prefix_keys: dict[str, tuple[str, str | None]] = {}
    for _, _, parsed in parsed_items:
        if not parsed.unmatched_tail:
            k = normalize_key(parsed.primary_title)
            if k:
                known_prefix_keys[k] = (parsed.primary_title, parsed.alternate_title)
            if parsed.alternate_title:
                combo = normalize_key(f"{parsed.primary_title} {parsed.alternate_title}")
                if combo:
                    known_prefix_keys[combo] = (parsed.primary_title, parsed.alternate_title)

    # Pass 2: prefix match for trailing subtitles like "Youjo Senki (Saga of Tanya the Evil) Operation Desert Pasta"
    resolved_items: list[tuple[str, Path, ParsedFolderName]] = []
    for bucket, sdir, parsed in parsed_items:
        if parsed.unmatched_tail and parsed.base_prefix_raw:
            base_parsed = parse_folder_name(parsed.base_prefix_raw)
            base_key = normalize_key(base_parsed.primary_title)
            if base_key in known_prefix_keys:
                canon_primary, canon_alt = known_prefix_keys[base_key]
                parsed = ParsedFolderName(
                    primary_title=canon_primary,
                    alternate_title=canon_alt or base_parsed.alternate_title,
                    kind="special",
                    season_number=92,
                    special_subtitle=parsed.unmatched_tail,
                )
        resolved_items.append((bucket, sdir, parsed))

    # Build seasons grouped by franchise_id
    franchises_map: dict[str, AnimeFranchise] = {}
    local_cd_by_season: dict[str, tuple[str | None, str | None]] = {}

    for bucket, season_dir, parsed in resolved_items:
        franchise_key = normalize_key(parsed.primary_title) or normalize_key(season_dir.name)
        franchise_id = stable_id("fr", franchise_key)
        rel_dir = season_dir.relative_to(container_root).as_posix()
        season_id = stable_id("sn", rel_dir)

        video_paths = _collect_video_files(season_dir)
        total_videos = len(video_paths)

        parsed_eps: list[tuple[tuple[int, int, float, str], EpisodeItem]] = []
        explicit_count = 0
        for vpath in video_paths:
            stat = vpath.stat()
            ep_parsed = parse_episode_filename(
                vpath.name,
                default_season=parsed.season_number,
                folder_total_videos=total_videos,
            )
            if ep_parsed.explicit_number:
                explicit_count += 1
            rel_path = vpath.relative_to(container_root).as_posix()
            ep_item = EpisodeItem(
                id=stable_id("ep", rel_path),
                filename=vpath.name,
                relative_path=rel_path,
                container_path=vpath.as_posix(),
                size_bytes=int(stat.st_size),
                mtime=_format_mtime(stat.st_mtime),
                episode_number=ep_parsed.episode_number,
                season_number=ep_parsed.season_hint if ep_parsed.season_hint is not None else parsed.season_number,
                is_special=ep_parsed.is_special,
                special_label=ep_parsed.special_label,
                parse_confidence=ep_parsed.parse_confidence,
            )
            s_key = episode_sort_key(
                ep_parsed.episode_number,
                ep_parsed.season_hint,
                ep_parsed.is_special,
                parsed.season_number,
                vpath.name,
            )
            parsed_eps.append((s_key, ep_item))

        parsed_eps.sort(key=lambda item: item[0])
        sorted_episodes = [item[1] for item in parsed_eps]

        effective_kind = parsed.kind
        if effective_kind == "season" and parsed.season_number == 1 and total_videos == 1 and explicit_count == 0:
            effective_kind = "movie"

        local_bg, local_logo = _discover_local_cd_art(season_dir)
        local_cd_by_season[season_id] = (local_bg, local_logo)
        artwork = resolve_franchise_artwork(franchise_id, local_bg, local_logo, cfg_root)

        missing_eps = _detect_missing_episodes(sorted_episodes, effective_kind)
        total_size = sum(ep.size_bytes for ep in sorted_episodes)

        season_entry = SeasonEntry(
            id=season_id,
            franchise_id=franchise_id,
            bucket=bucket,
            folder_name=season_dir.name,
            relative_dir=rel_dir,
            container_dir=season_dir.as_posix(),
            primary_title=parsed.primary_title,
            alternate_title=parsed.alternate_title,
            season_number=parsed.season_number,
            kind=effective_kind,
            special_subtitle=parsed.special_subtitle,
            episodes=sorted_episodes,
            total_size_bytes=total_size,
            episode_count=len(sorted_episodes),
            artwork=artwork,
            is_empty=(len(sorted_episodes) == 0),
            has_missing_episodes=bool(missing_eps),
            missing_episode_numbers=missing_eps,
        )

        if franchise_id not in franchises_map:
            display_name = (
                f"{parsed.primary_title} ({parsed.alternate_title})"
                if parsed.alternate_title
                else parsed.primary_title
            )
            franchises_map[franchise_id] = AnimeFranchise(
                id=franchise_id,
                primary_title=parsed.primary_title,
                alternate_title=parsed.alternate_title,
                display_name=display_name,
                external_ids=ext_ids_map.get(franchise_id, ExternalIds()),
                seasons=[],
            )
        elif not franchises_map[franchise_id].alternate_title and parsed.alternate_title:
            franchises_map[franchise_id].alternate_title = parsed.alternate_title
            franchises_map[franchise_id].display_name = (
                f"{franchises_map[franchise_id].primary_title} ({parsed.alternate_title})"
            )

        franchises_map[franchise_id].seasons.append(season_entry)

    # Sort seasons within each franchise and inherit Season 1 artwork when missing
    kind_priority = {"season": 0, "movie": 1, "ova": 2, "special": 3}
    franchises: list[AnimeFranchise] = []
    for franchise in franchises_map.values():
        franchise.seasons.sort(
            key=lambda s: (kind_priority.get(s.kind, 9), s.season_number, s.folder_name.lower())
        )
        # Find best donor artwork (prefer Season 1 with local or fetched art)
        donor_bg: ArtworkInfo | None = None
        donor_logo: ArtworkInfo | None = None
        for s in franchise.seasons:
            if s.artwork.background_jpg and donor_bg is None:
                donor_bg = s.artwork
            if s.artwork.logo_png and donor_logo is None:
                donor_logo = s.artwork

        for s in franchise.seasons:
            changed = False
            if not s.artwork.background_jpg and donor_bg and donor_bg.background_jpg:
                s.artwork.background_jpg = donor_bg.background_jpg
                s.artwork.bg_dimensions = donor_bg.bg_dimensions
                if s.artwork.source == "none":
                    s.artwork.source = donor_bg.source
                changed = True
            if not s.artwork.logo_png and donor_logo and donor_logo.logo_png:
                s.artwork.logo_png = donor_logo.logo_png
                s.artwork.logo_dimensions = donor_logo.logo_dimensions
                if s.artwork.source == "none":
                    s.artwork.source = donor_logo.source
                changed = True
            if changed:
                s.artwork.inherited = True

        franchise.total_size_bytes = sum(s.total_size_bytes for s in franchise.seasons)
        franchise.total_episodes = sum(s.episode_count for s in franchise.seasons)
        franchise.has_poster = any(bool(s.artwork.background_jpg) for s in franchise.seasons)
        franchise.has_logo = any(bool(s.artwork.logo_png) for s in franchise.seasons)
        franchises.append(franchise)

    franchises.sort(key=lambda f: f.primary_title.lower())
    return LibraryIndex(
        scanned_at=datetime.now(timezone.utc).isoformat(),
        container_root=str(container_root),
        franchises=franchises,
        total_size_bytes=sum(f.total_size_bytes for f in franchises),
        total_franchises=len(franchises),
        total_seasons=sum(len(f.seasons) for f in franchises),
        total_episodes=sum(f.total_episodes for f in franchises),
    )
