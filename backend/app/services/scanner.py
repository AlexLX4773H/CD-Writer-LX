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
    AnimeRootMapping,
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

_ROMAN_SEASON_MAP: dict[str, int] = {
    "II": 2,
    "III": 3,
    "IV": 4,
    "V": 5,
    "VI": 6,
    "VII": 7,
    "VIII": 8,
    "IX": 9,
    "X": 10,
}

_RE_TRAILING_SUFFIX = re.compile(
    r"^(?P<base>.+?)\s+(?P<suffix>"
    r"Season\s+(?P<snum>\d+)"
    r"|(?P<sord>\d+)(?:st|nd|rd|th)\s+Season"
    r"|(?:Part|Cour)\s+(?P<partnum>\d+|II|III|IV|V|VI|VII|VIII|IX|X)"
    r"|S(?P<sshort>\d{1,2})"
    r"|OVAs?|OADs?|Specials?|Movies?"
    r")$",
    re.IGNORECASE,
)
_RE_TRAILING_ROMAN = re.compile(r"^(?P<base>.+?)\s+(?P<roman>II|III|IV|V|VI|VII|VIII|IX|X)$")
_RE_TITLE_AND_ALT = re.compile(r"^(?P<primary>.+?)\s*\((?P<alt>[^()]+)\)\s*(?P<tail>.*)$")
_RE_INTERNAL_SUBDIR = re.compile(
    r"^(?:Season\s*\d+|S\d{1,2}|Part\s*\d+|Cour\s*\d+|Extras?|Specials?|OVAs?|OADs?|NC|Language\s+Options|Scans|CD|\[.+\].*)$",
    re.IGNORECASE,
)
_RE_SUBFOLDER_SEASON = re.compile(r"^(?:Season|Part|Cour)\s*(?P<num>\d+)$", re.IGNORECASE)
_RE_LEVEL_TAIL = re.compile(r"^(?:Level|Season|Part|Cour)\s+(?P<num>\d+)$", re.IGNORECASE)
_RE_TRAILING_UNCENSORED = re.compile(r"^(?P<head>.+?)\s+U$")
_RE_OVA_WORDS = re.compile(r"\b(?:ova|oad)s?\b", re.IGNORECASE)
_RE_MOVIE_WORDS = re.compile(r"\b(?:movie|film|theatrical)\b", re.IGNORECASE)
_RE_NON_MOVIE_SPECIAL_WORDS = re.compile(
    r"\b(?:specials?|ova|oad|4-koma|petit|mini|break\s+time|extras?|nc|teaser|pv)\b",
    re.IGNORECASE,
)
_LETTER_SEASON_MAP: dict[str, int] = {"R": 2, "S": 2, "T": 3, "Z": 2}


@dataclass
class ParsedFolderName:
    primary_title: str
    alternate_title: str | None
    kind: Literal["season", "movie", "ova", "special"]
    season_number: int
    special_subtitle: str | None = None
    unmatched_tail: str | None = None
    base_prefix_raw: str | None = None
    is_uncensored: bool = False


def normalize_key(text: str) -> str:
    """Canonical lowercase alphanumeric key for franchise matching."""
    cleaned = text.replace("’", "'").replace("`", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"[^a-z0-9]+", "", cleaned.lower())


def _word_tokens(text: str) -> tuple[str, ...]:
    """Word-boundary alphanumeric tokens for safe franchise prefix matching."""
    cleaned = text.replace("’", "'").replace("`", "'").replace("“", '"').replace("”", '"')
    return tuple(re.findall(r"[a-z0-9]+", cleaned.lower()))


def _extract_tail_after_tokens(text: str, prefix_len: int) -> str:
    cleaned = text.replace("’", "'").replace("`", "'")
    spans = list(re.finditer(r"[a-z0-9]+", cleaned, re.IGNORECASE))
    if len(spans) <= prefix_len or prefix_len <= 0:
        return ""
    return text[spans[prefix_len - 1].end() :].strip(" -–—:·")


def stable_id(prefix: str, value: str) -> str:
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def parse_folder_name(folder_name: str) -> ParsedFolderName:
    """
    Parse structured anime folder names:
    <Primary Title> [(<Alternate Title>)] [<Season N | Sxx | II..X | Part N | OVA | OAD | Special | Movie>]
    Defaults to Season 1 when no trailing suffix is present.
    """
    name = folder_name.strip()
    is_uncensored = False
    unc_outer = _RE_TRAILING_UNCENSORED.match(name)
    if unc_outer:
        is_uncensored = True
        name = unc_outer.group("head").strip()

    kind: Literal["season", "movie", "ova", "special"] = "season"
    season_number = 1
    base = name
    matched_suffix_raw: str | None = None

    suffix_match = _RE_TRAILING_SUFFIX.match(name)
    if suffix_match:
        base = suffix_match.group("base").strip()
        matched_suffix_raw = suffix_match.group("suffix").strip()
        raw_suffix = matched_suffix_raw.lower()
        if suffix_match.group("snum"):
            kind = "season"
            season_number = int(suffix_match.group("snum"))
        elif suffix_match.group("sord"):
            kind = "season"
            season_number = int(suffix_match.group("sord"))
        elif suffix_match.group("partnum"):
            part_val = suffix_match.group("partnum").upper()
            kind = "season"
            season_number = int(part_val) if part_val.isdigit() else _ROMAN_SEASON_MAP.get(part_val, 2)
        elif suffix_match.group("sshort"):
            kind = "season"
            season_number = int(suffix_match.group("sshort"))
        elif raw_suffix.startswith(("ova", "oad")):
            kind = "ova"
            season_number = 90
        elif raw_suffix.startswith("special"):
            kind = "special"
            season_number = 91
        elif raw_suffix.startswith("movie"):
            kind = "movie"
            season_number = 95
    else:
        roman_match = _RE_TRAILING_ROMAN.match(name)
        if roman_match:
            base = roman_match.group("base").strip()
            matched_suffix_raw = roman_match.group("roman")
            kind = "season"
            season_number = _ROMAN_SEASON_MAP[matched_suffix_raw]

    unc_base = _RE_TRAILING_UNCENSORED.match(base)
    if unc_base:
        is_uncensored = True
        base = unc_base.group("head").strip()

    alt_match = _RE_TITLE_AND_ALT.match(base)
    if alt_match:
        primary = alt_match.group("primary").strip()
        alt = alt_match.group("alt").strip()
        tail = alt_match.group("tail").strip()
        if tail:
            full_tail = f"{tail} {matched_suffix_raw}".strip() if matched_suffix_raw else tail
            # e.g. "Youjo Senki (Saga of Tanya the Evil) Operation Desert Pasta"
            # or "The Seven Deadly Sins (Nanatsu no Taizai) Four Knights of the Apocalypse Season 2"
            return ParsedFolderName(
                primary_title=f"{primary} {tail}".strip(),
                alternate_title=alt,
                kind=kind,
                season_number=season_number,
                unmatched_tail=full_tail,
                base_prefix_raw=f"{primary} ({alt})",
                is_uncensored=is_uncensored,
            )
        return ParsedFolderName(
            primary_title=primary,
            alternate_title=alt,
            kind=kind,
            season_number=season_number,
            is_uncensored=is_uncensored,
        )

    return ParsedFolderName(
        primary_title=base,
        alternate_title=None,
        kind=kind,
        season_number=season_number,
        is_uncensored=is_uncensored,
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
    bgs, logos = _discover_local_cd_gallery(season_dir)
    return (bgs[0] if bgs else None, logos[0] if logos else None)


def _discover_local_cd_gallery(season_dir: Path) -> tuple[list[str], list[str]]:
    """Read-only lookup of `<season_dir>/cd/` returning all poster JPEGs and logo PNGs."""
    cd_dir: Path | None = None
    try:
        for child in season_dir.iterdir():
            if child.is_dir() and child.name.lower() == "cd":
                cd_dir = child
                break
    except OSError:
        return ([], [])

    if not cd_dir:
        return ([], [])

    bgs: list[str] = []
    logos: list[str] = []
    for item in sorted(cd_dir.iterdir(), key=lambda p: p.name.lower()):
        if not item.is_file():
            continue
        ext = item.suffix.lower()
        if ext in {".jpg", ".jpeg"}:
            bgs.append(str(item))
        elif ext == ".png":
            logos.append(str(item))
    return (bgs, logos)


def _list_art_files(folder: Path) -> tuple[list[str], list[str]]:
    if not folder.exists() or not folder.is_dir():
        return ([], [])
    bgs: list[str] = []
    logos: list[str] = []
    for preferred_bg in ("poster.jpg", "poster.jpeg", "background.jpg"):
        p = folder / preferred_bg
        if p.is_file():
            bgs.append(str(p))
    for item in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if item.is_file() and item.suffix.lower() in {".jpg", ".jpeg"}:
            if str(item) not in bgs:
                bgs.append(str(item))

    preferred_logo = folder / "logo.png"
    if preferred_logo.is_file():
        logos.append(str(preferred_logo))
    for item in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if item.is_file() and item.suffix.lower() == ".png":
            if str(item) not in logos:
                logos.append(str(item))
    return (bgs, logos)


def _find_cached_art(folder: Path) -> tuple[str | None, str | None]:
    bgs, logos = _list_art_files(folder)
    return (bgs[0] if bgs else None, logos[0] if logos else None)


def resolve_franchise_artwork(
    franchise_id: str,
    local_cd_bg: str | None,
    local_cd_logo: str | None,
    config_root: Path,
    season_id: str | None = None,
    local_cd_bgs: list[str] | None = None,
    local_cd_logos: list[str] | None = None,
) -> ArtworkInfo:
    """
    Resolve artwork according to precedence:
    1. Custom upload (season-specific then franchise-wide)
    2. Local <season_folder>/cd/
    3. Fetched cache (season-specific then franchise-wide)
    Also collects all saved poster/logo variants for optional multi-art selection.
    """
    custom_s_bgs, custom_s_logos = (
        _list_art_files(config_root / "custom_art" / franchise_id / "seasons" / season_id)
        if season_id
        else ([], [])
    )
    custom_f_bgs, custom_f_logos = _list_art_files(config_root / "custom_art" / franchise_id)
    fetched_s_bgs, fetched_s_logos = (
        _list_art_files(config_root / "artwork" / franchise_id / "seasons" / season_id)
        if season_id
        else ([], [])
    )
    fetched_f_bgs, fetched_f_logos = _list_art_files(config_root / "artwork" / franchise_id)

    cd_bgs = list(local_cd_bgs or ([local_cd_bg] if local_cd_bg else []))
    cd_logos = list(local_cd_logos or ([local_cd_logo] if local_cd_logo else []))

    custom_bg = (custom_s_bgs[0] if custom_s_bgs else None) or (custom_f_bgs[0] if custom_f_bgs else None)
    custom_logo = (custom_s_logos[0] if custom_s_logos else None) or (custom_f_logos[0] if custom_f_logos else None)
    fetched_bg = (fetched_s_bgs[0] if fetched_s_bgs else None) or (fetched_f_bgs[0] if fetched_f_bgs else None)
    fetched_logo = (fetched_s_logos[0] if fetched_s_logos else None) or (fetched_f_logos[0] if fetched_f_logos else None)

    bg_path = custom_bg or local_cd_bg or fetched_bg
    logo_path = custom_logo or local_cd_logo or fetched_logo

    saved_posters = list(dict.fromkeys([*custom_s_bgs, *cd_bgs, *fetched_s_bgs, *custom_f_bgs, *fetched_f_bgs]))
    saved_logos = list(dict.fromkeys([*custom_s_logos, *cd_logos, *fetched_s_logos, *custom_f_logos, *fetched_f_logos]))

    source: Literal[
        "local_cd",
        "fetched_fanart",
        "fetched_tmdb",
        "fetched_anilist",
        "custom_upload",
        "none",
    ] = "none"
    scope: Literal["franchise", "season", "local_cd", "none"] = "none"

    if custom_bg or custom_logo:
        source = "custom_upload"
        scope = "season" if (custom_s_bgs or custom_s_logos) else "franchise"
    elif local_cd_bg or local_cd_logo:
        source = "local_cd"
        scope = "local_cd"
    elif fetched_bg or fetched_logo:
        has_season_fetched = bool(fetched_s_bgs or fetched_s_logos)
        scope = "season" if has_season_fetched else "franchise"
        meta_path = (
            (config_root / "artwork" / franchise_id / "seasons" / season_id / "meta.json")
            if (has_season_fetched and season_id)
            else (config_root / "artwork" / franchise_id / "meta.json")
        )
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
        saved_posters=saved_posters,
        saved_logos=saved_logos,
        scope=scope,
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
    name = directory.name.strip()
    if BUCKET_DIR_PATTERN.match(name):
        return True
    # Structured anime folders (containing alternate title parens or trailing season suffix) are never buckets
    if "(" in name or _RE_TRAILING_SUFFIX.match(name) or _RE_TRAILING_ROMAN.match(name):
        return False
    try:
        child_dirs = [
            c for c in directory.iterdir() if c.is_dir() and c.name.lower() not in IGNORED_DIRS
        ]
    except OSError:
        return False
    if len(child_dirs) >= 2:
        if any(_RE_INTERNAL_SUBDIR.match(c.name.strip()) for c in child_dirs):
            return False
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
    roots: list[AnimeRootMapping] | None = None,
) -> LibraryIndex:
    """
    Strictly read-only recursive scan of one or more configured anime roots.
    NEVER modifies, deletes, renames, or moves any file or folder in any root.
    """
    cfg_root = config_root or get_config_container_root()
    ext_ids_map = external_ids_by_franchise or {}

    if roots is None:
        effective_roots = [
            AnimeRootMapping(
                id="default",
                label="Primary",
                container_path=str(container_root),
                windows_host_root="",
                enabled=True,
            )
        ]
    else:
        effective_roots = [r for r in roots if r.enabled and r.container_path.strip()]

    active_roots = [
        (r, Path(r.container_path))
        for r in effective_roots
        if Path(r.container_path).exists() and Path(r.container_path).is_dir()
    ]

    if not active_roots:
        return LibraryIndex(
            scanned_at=datetime.now(timezone.utc).isoformat(),
            container_root=str(container_root),
            roots=effective_roots,
        )

    multi_root = len(active_roots) > 1
    season_targets: list[tuple[AnimeRootMapping, Path, str, Path]] = []
    for root_cfg, root_path in active_roots:
        for top_entry in sorted(root_path.iterdir(), key=lambda p: p.name.lower()):
            if not top_entry.is_dir() or top_entry.name.lower() in IGNORED_DIRS:
                continue
            if _is_bucket_dir(top_entry):
                bucket_name = f"{root_cfg.label} / {top_entry.name}" if multi_root else top_entry.name
                for sub in sorted(top_entry.iterdir(), key=lambda p: p.name.lower()):
                    if sub.is_dir() and sub.name.lower() not in IGNORED_DIRS:
                        season_targets.append((root_cfg, root_path, bucket_name, sub))
            else:
                bucket_name = root_cfg.label if multi_root else "Root"
                season_targets.append((root_cfg, root_path, bucket_name, top_entry))

    # Pass 1: parse all folder names to collect known franchise prefixes
    parsed_items: list[tuple[AnimeRootMapping, Path, str, Path, ParsedFolderName]] = [
        (rcfg, rpath, bucket, sdir, parse_folder_name(sdir.name))
        for rcfg, rpath, bucket, sdir in season_targets
    ]
    known_prefix_keys: dict[str, tuple[str, str | None]] = {}
    known_by_tokens: dict[tuple[str, ...], tuple[str, str | None]] = {}
    base_season1_tokens: set[tuple[str, ...]] = set()
    suffix_children_counts: dict[tuple[str, ...], int] = {}

    for _, _, _, _, parsed in parsed_items:
        if not parsed.unmatched_tail:
            k = normalize_key(parsed.primary_title)
            if k:
                known_prefix_keys[k] = (parsed.primary_title, parsed.alternate_title)
            if parsed.alternate_title:
                combo = normalize_key(f"{parsed.primary_title} {parsed.alternate_title}")
                if combo:
                    known_prefix_keys[combo] = (parsed.primary_title, parsed.alternate_title)

            toks = _word_tokens(parsed.primary_title)
            if toks:
                if parsed.kind == "season" and parsed.season_number == 1:
                    base_season1_tokens.add(toks)
                    known_by_tokens[toks] = (parsed.primary_title, parsed.alternate_title)
                else:
                    suffix_children_counts[toks] = suffix_children_counts.get(toks, 0) + 1
                    known_by_tokens.setdefault(toks, (parsed.primary_title, parsed.alternate_title))

    standalone_subfranchises = {
        tok for tok in base_season1_tokens if suffix_children_counts.get(tok, 0) >= 1
    }
    eligible_parent_tokens = [
        tok
        for tok in known_by_tokens
        if tok in base_season1_tokens or suffix_children_counts.get(tok, 0) >= 2
    ]
    eligible_parent_tokens.sort(key=len, reverse=True)

    # Pass 2: prefix match for trailing subtitles like "Youjo Senki (Saga of Tanya the Evil) Operation Desert Pasta",
    # unparenthesized lettered seasons ("Himouto! Umaru-chan R Season 2", "Umaru-chan S Specials", "<Show> R"),
    # and standalone named movies/specials ("Overlord The Sacred Kingdom", "Spy x Family Code White").
    resolved_items: list[tuple[AnimeRootMapping, Path, str, Path, ParsedFolderName]] = []
    for rcfg, rpath, bucket, sdir, parsed in parsed_items:
        if parsed.unmatched_tail and parsed.base_prefix_raw:
            base_parsed = parse_folder_name(parsed.base_prefix_raw)
            base_key = normalize_key(base_parsed.primary_title)
            if base_key in known_prefix_keys:
                canon_primary, canon_alt = known_prefix_keys[base_key]
                lvl_match = _RE_LEVEL_TAIL.match(parsed.unmatched_tail.strip())
                if lvl_match:
                    parsed = ParsedFolderName(
                        primary_title=canon_primary,
                        alternate_title=canon_alt or base_parsed.alternate_title,
                        kind="season",
                        season_number=int(lvl_match.group("num")),
                        is_uncensored=parsed.is_uncensored,
                    )
                else:
                    parsed = ParsedFolderName(
                        primary_title=canon_primary,
                        alternate_title=canon_alt or base_parsed.alternate_title,
                        kind="special",
                        season_number=92,
                        special_subtitle=parsed.unmatched_tail,
                        is_uncensored=parsed.is_uncensored,
                    )
        else:
            item_toks = _word_tokens(parsed.primary_title)
            if item_toks and item_toks not in standalone_subfranchises:
                matched_parent = next(
                    (
                        ptok
                        for ptok in eligible_parent_tokens
                        if len(ptok) < len(item_toks) and item_toks[: len(ptok)] == ptok
                    ),
                    None,
                )
                if matched_parent is not None:
                    canon_primary, canon_alt = known_by_tokens[matched_parent]
                    tail_str = _extract_tail_after_tokens(parsed.primary_title, len(matched_parent))
                    tail_clean = tail_str.strip()
                    has_explicit_suffix = parsed.kind != "season" or parsed.season_number > 1
                    if has_explicit_suffix:
                        parsed = ParsedFolderName(
                            primary_title=canon_primary,
                            alternate_title=canon_alt or parsed.alternate_title,
                            kind=parsed.kind,
                            season_number=parsed.season_number,
                            special_subtitle=tail_clean or parsed.special_subtitle,
                            is_uncensored=parsed.is_uncensored,
                        )
                    elif tail_clean and _RE_OVA_WORDS.search(tail_clean):
                        parsed = ParsedFolderName(
                            primary_title=canon_primary,
                            alternate_title=canon_alt or parsed.alternate_title,
                            kind="ova",
                            season_number=90,
                            special_subtitle=tail_clean,
                            is_uncensored=parsed.is_uncensored,
                        )
                    elif tail_clean and _RE_MOVIE_WORDS.search(tail_clean):
                        parsed = ParsedFolderName(
                            primary_title=canon_primary,
                            alternate_title=canon_alt or parsed.alternate_title,
                            kind="movie",
                            season_number=95,
                            special_subtitle=tail_clean,
                            is_uncensored=parsed.is_uncensored,
                        )
                    elif tail_clean and _RE_LEVEL_TAIL.match(tail_clean):
                        lvl_num = int(_RE_LEVEL_TAIL.match(tail_clean).group("num"))  # type: ignore[union-attr]
                        parsed = ParsedFolderName(
                            primary_title=canon_primary,
                            alternate_title=canon_alt or parsed.alternate_title,
                            kind="season",
                            season_number=lvl_num,
                            is_uncensored=parsed.is_uncensored,
                        )
                    elif tail_clean in _LETTER_SEASON_MAP:
                        parsed = ParsedFolderName(
                            primary_title=canon_primary,
                            alternate_title=canon_alt or parsed.alternate_title,
                            kind="season",
                            season_number=_LETTER_SEASON_MAP[tail_clean],
                            special_subtitle=tail_clean,
                            is_uncensored=parsed.is_uncensored,
                        )
                    elif tail_clean:
                        parsed = ParsedFolderName(
                            primary_title=canon_primary,
                            alternate_title=canon_alt or parsed.alternate_title,
                            kind="special",
                            season_number=93,
                            special_subtitle=tail_clean,
                            is_uncensored=parsed.is_uncensored,
                        )
        resolved_items.append((rcfg, rpath, bucket, sdir, parsed))

    # Build seasons grouped by franchise_id
    franchises_map: dict[str, AnimeFranchise] = {}
    local_cd_by_season: dict[str, tuple[str | None, str | None]] = {}

    for root_cfg, root_path, bucket, season_dir, parsed in resolved_items:
        franchise_key = normalize_key(parsed.primary_title) or normalize_key(season_dir.name)
        franchise_id = stable_id("fr", franchise_key)
        rel_dir = season_dir.relative_to(root_path).as_posix()
        id_seed = rel_dir if root_cfg.id in {"default", "root_1"} else f"{root_cfg.id}:{rel_dir}"
        season_id = stable_id("sn", id_seed)

        video_paths = _collect_video_files(season_dir)
        total_videos = len(video_paths)

        parsed_eps: list[tuple[tuple[int, int, float, str], EpisodeItem]] = []
        explicit_count = 0
        for vpath in video_paths:
            stat = vpath.stat()
            sub_season_hint: int | None = None
            for part in vpath.relative_to(season_dir).parts[:-1]:
                sm = _RE_SUBFOLDER_SEASON.match(part.strip())
                if sm:
                    sub_season_hint = int(sm.group("num"))
            ep_parsed = parse_episode_filename(
                vpath.name,
                default_season=parsed.season_number,
                folder_total_videos=total_videos,
            )
            if ep_parsed.explicit_number:
                explicit_count += 1
            rel_path = vpath.relative_to(root_path).as_posix()
            ep_id_seed = rel_path if root_cfg.id in {"default", "root_1"} else f"{root_cfg.id}:{rel_path}"
            eff_season_hint = ep_parsed.season_hint if ep_parsed.season_hint is not None else sub_season_hint
            ep_item = EpisodeItem(
                id=stable_id("ep", ep_id_seed),
                filename=vpath.name,
                relative_path=rel_path,
                container_path=vpath.as_posix(),
                size_bytes=int(stat.st_size),
                mtime=_format_mtime(stat.st_mtime),
                episode_number=ep_parsed.episode_number,
                season_number=eff_season_hint if eff_season_hint is not None else parsed.season_number,
                is_special=ep_parsed.is_special,
                special_label=ep_parsed.special_label,
                parse_confidence=ep_parsed.parse_confidence,
            )
            s_key = episode_sort_key(
                ep_parsed.episode_number,
                eff_season_hint,
                ep_parsed.is_special,
                parsed.season_number,
                vpath.name,
            )
            parsed_eps.append((s_key, ep_item))

        parsed_eps.sort(key=lambda item: item[0])
        sorted_episodes = [item[1] for item in parsed_eps]

        effective_kind = parsed.kind
        effective_season_number = parsed.season_number
        if effective_kind == "season" and effective_season_number == 1 and total_videos == 1 and explicit_count == 0:
            effective_kind = "movie"
            effective_season_number = 95
        elif (
            effective_kind == "special"
            and effective_season_number == 93
            and total_videos == 1
            and explicit_count == 0
            and not _RE_NON_MOVIE_SPECIAL_WORDS.search(parsed.special_subtitle or "")
        ):
            effective_kind = "movie"
            effective_season_number = 95

        local_bgs, local_logos = _discover_local_cd_gallery(season_dir)
        local_bg = local_bgs[0] if local_bgs else None
        local_logo = local_logos[0] if local_logos else None
        local_cd_by_season[season_id] = (local_bg, local_logo)
        artwork = resolve_franchise_artwork(
            franchise_id,
            local_bg,
            local_logo,
            cfg_root,
            season_id=season_id,
            local_cd_bgs=local_bgs,
            local_cd_logos=local_logos,
        )

        missing_eps = _detect_missing_episodes(sorted_episodes, effective_kind)
        total_size = sum(ep.size_bytes for ep in sorted_episodes)

        season_entry = SeasonEntry(
            id=season_id,
            franchise_id=franchise_id,
            bucket=bucket,
            root_id=root_cfg.id,
            root_label=root_cfg.label,
            source_container_root=root_path.as_posix(),
            source_windows_root=root_cfg.windows_host_root,
            folder_name=season_dir.name,
            relative_dir=rel_dir,
            container_dir=season_dir.as_posix(),
            primary_title=parsed.primary_title,
            alternate_title=parsed.alternate_title,
            season_number=effective_season_number,
            kind=effective_kind,
            special_subtitle=parsed.special_subtitle,
            episodes=sorted_episodes,
            total_size_bytes=total_size,
            episode_count=len(sorted_episodes),
            artwork=artwork,
            is_empty=(len(sorted_episodes) == 0),
            has_missing_episodes=bool(missing_eps),
            missing_episode_numbers=missing_eps,
            is_uncensored=parsed.is_uncensored,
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
                if not s.artwork.saved_posters:
                    s.artwork.saved_posters = list(donor_bg.saved_posters)
                if s.artwork.source == "none":
                    s.artwork.source = donor_bg.source
                if s.artwork.scope == "none":
                    s.artwork.scope = donor_bg.scope
                changed = True
            if not s.artwork.logo_png and donor_logo and donor_logo.logo_png:
                s.artwork.logo_png = donor_logo.logo_png
                s.artwork.logo_dimensions = donor_logo.logo_dimensions
                if not s.artwork.saved_logos:
                    s.artwork.saved_logos = list(donor_logo.saved_logos)
                if s.artwork.source == "none":
                    s.artwork.source = donor_logo.source
                if s.artwork.scope == "none":
                    s.artwork.scope = donor_logo.scope
                changed = True
            if changed:
                s.artwork.inherited = True

        franchise.total_size_bytes = sum(s.total_size_bytes for s in franchise.seasons)
        franchise.total_episodes = sum(s.episode_count for s in franchise.seasons)
        franchise.has_poster = any(bool(s.artwork.background_jpg) for s in franchise.seasons)
        franchise.has_logo = any(bool(s.artwork.logo_png) for s in franchise.seasons)
        franchise.is_uncensored = any(s.is_uncensored for s in franchise.seasons)
        franchises.append(franchise)

    franchises.sort(key=lambda f: f.primary_title.lower())
    return LibraryIndex(
        scanned_at=datetime.now(timezone.utc).isoformat(),
        container_root=str(active_roots[0][1]),
        roots=effective_roots,
        franchises=franchises,
        total_size_bytes=sum(f.total_size_bytes for f in franchises),
        total_franchises=len(franchises),
        total_seasons=sum(len(f.seasons) for f in franchises),
        total_episodes=sum(f.total_episodes for f in franchises),
    )
