from __future__ import annotations

import re
from pathlib import Path

from app.models.library import AnimeFranchise, EpisodeItem, LibraryIndex, SeasonEntry
from app.models.planner import LongPathRenameCandidate, PlannedDisc
from app.services.dxp_generator import (
    CDBURNERXP_MAX_PATH,
    sanitize_windows_filename,
    to_windows_path,
)
from app.services.scanner import VIDEO_EXTENSIONS

CDBURNERXP_MAX_DIR = 247
TARGET_SHORT_FILENAME_MAX = 60
_RE_ILLEGAL_WIN_CHARS = re.compile(r'[\\/:*?"<>|]')


def _format_episode_tag(ep: EpisodeItem, default_season: int) -> str:
    s_num = ep.season_number if ep.season_number > 0 else max(1, default_season)
    ep_int = int(ep.episode_number)
    if ep.is_special:
        label_l = (ep.special_label or "").lower()
        if ep.season_number > 0:
            kind_code = "OVA" if "ova" in label_l else "S"
            return f"S{s_num:02d}{kind_code}{ep_int:02d}"
        kw = "OVA" if "ova" in label_l else ("OAD" if "oad" in label_l else "Special")
        return f"{kw} {ep_int:02d}"

    if ep.episode_number == ep_int:
        ep_part = f"{ep_int:02d}"
    else:
        frac = str(ep.episode_number).split(".", 1)[1]
        ep_part = f"{ep_int:02d}.{frac}"
    return f"S{s_num:02d}E{ep_part}"


def _trim_word_boundary(text: str, max_len: int) -> str:
    cleaned = sanitize_windows_filename(text, max_len=max_len)
    if len(cleaned) <= max_len:
        return cleaned
    clipped = cleaned[:max_len].rstrip(" .-_")
    last_space = clipped.rfind(" ")
    if last_space >= max(6, max_len // 2):
        clipped = clipped[:last_space].rstrip(" .-_")
    return clipped or cleaned[:max_len].rstrip(" .-_")


def propose_short_episode_filename(
    ep: EpisodeItem,
    franchise_title: str,
    season_number: int,
    max_filename_len: int,
    used_names_lower: set[str],
) -> str:
    """Propose a concise Windows/Joliet-safe episode filename retaining season & episode identity."""
    ext = Path(ep.filename).suffix or ".mkv"
    tag = _format_episode_tag(ep, season_number)
    budget = max(len(tag) + len(ext), min(max_filename_len, TARGET_SHORT_FILENAME_MAX))

    dash_suffix = f" - {tag}{ext}"
    space_suffix = f" {tag}{ext}"
    if budget - len(dash_suffix) >= 10:
        title_part = _trim_word_boundary(franchise_title, budget - len(dash_suffix))
        base_stem = f"{title_part} - {tag}"
    elif budget - len(space_suffix) >= 4:
        initials = "".join(w[0].upper() for w in re.findall(r"[A-Za-z0-9]+", franchise_title))
        pref_budget = budget - len(space_suffix)
        short_pref = (initials or sanitize_windows_filename(franchise_title, pref_budget))[:pref_budget].strip()
        base_stem = f"{short_pref} {tag}" if short_pref else tag
    else:
        base_stem = tag

    candidate = f"{base_stem}{ext}"
    if len(candidate) > max_filename_len:
        candidate = f"{tag}{ext}"
        base_stem = tag

    if candidate.lower() in used_names_lower:
        for idx in range(2, 100):
            disambig = f"_{idx}"
            avail_stem = max(1, max_filename_len - len(ext) - len(disambig))
            trimmed_stem = base_stem[:avail_stem].rstrip(" .-_") or tag[:avail_stem]
            trial = f"{trimmed_stem}{disambig}{ext}"
            if trial.lower() not in used_names_lower:
                candidate = trial
                break

    used_names_lower.add(candidate.lower())
    return candidate


def _collect_existing_dir_names(season: SeasonEntry, parent_dir: Path) -> set[str]:
    names = {ep.filename.lower() for ep in season.episodes}
    try:
        if parent_dir.is_dir():
            for child in parent_dir.iterdir():
                names.add(child.name.lower())
    except OSError:
        pass
    return names


def find_long_path_issues_for_discs(
    discs: list[PlannedDisc],
    library: LibraryIndex,
    default_windows_root: str,
) -> list[LongPathRenameCandidate]:
    """Identify allocated episodes whose Windows path exceeds CDBurnerXP's 259-char limit."""
    season_lookup: dict[str, SeasonEntry] = {
        s.id: s for f in library.franchises for s in f.seasons
    }
    franchise_lookup: dict[str, AnimeFranchise] = {f.id: f for f in library.franchises}

    issues: list[LongPathRenameCandidate] = []
    seen_ep_ids: set[str] = set()
    used_names_by_dir: dict[str, set[str]] = {}

    for disc in discs:
        for seg in disc.segments:
            season = season_lookup.get(seg.season_id)
            fr = franchise_lookup.get(seg.franchise_id)
            franchise_title = fr.primary_title if fr else seg.franchise_name
            seg_c_root = seg.source_container_root or library.container_root
            seg_w_root = seg.source_windows_root or default_windows_root

            for ep in seg.episodes:
                if ep.id in seen_ep_ids:
                    continue
                win_file = to_windows_path(ep.container_path, seg_c_root, seg_w_root)
                if len(win_file) <= CDBURNERXP_MAX_PATH:
                    continue

                seen_ep_ids.add(ep.id)
                win_parent = win_file.rsplit("\\", 1)[0] if "\\" in win_file else ""
                parent_dir = Path(ep.container_path).parent
                dir_key = str(parent_dir)
                if dir_key not in used_names_by_dir:
                    used_names_by_dir[dir_key] = (
                        _collect_existing_dir_names(season, parent_dir)
                        if season is not None
                        else {ep.filename.lower()}
                    )

                budget = CDBURNERXP_MAX_PATH - len(win_parent) - 1
                ext = Path(ep.filename).suffix or ".mkv"
                min_tag = _format_episode_tag(ep, seg.season_number)
                min_len = len(min_tag) + len(ext)

                if len(win_parent) > CDBURNERXP_MAX_DIR or budget < min_len:
                    proposed_name = f"{min_tag}{ext}"
                    proposed_win = f"{win_parent}\\{proposed_name}" if win_parent else proposed_name
                    issues.append(
                        LongPathRenameCandidate(
                            episode_id=ep.id,
                            season_id=seg.season_id,
                            franchise_id=seg.franchise_id,
                            franchise_title=franchise_title,
                            disc_index=disc.disc_index,
                            current_filename=ep.filename,
                            current_windows_path=win_file,
                            current_path_length=len(win_file),
                            proposed_filename=proposed_name,
                            proposed_windows_path=proposed_win,
                            proposed_path_length=len(proposed_win),
                            max_allowed_length=CDBURNERXP_MAX_PATH,
                            can_auto_shorten=False,
                            reason=(
                                f"Parent folder path is {len(win_parent)} chars (max {CDBURNERXP_MAX_DIR}); "
                                "shorten the anime folder or root path first."
                            ),
                        )
                    )
                    continue

                proposed_name = propose_short_episode_filename(
                    ep=ep,
                    franchise_title=franchise_title,
                    season_number=seg.season_number,
                    max_filename_len=budget,
                    used_names_lower=used_names_by_dir[dir_key],
                )
                proposed_win = f"{win_parent}\\{proposed_name}" if win_parent else proposed_name
                issues.append(
                    LongPathRenameCandidate(
                        episode_id=ep.id,
                        season_id=seg.season_id,
                        franchise_id=seg.franchise_id,
                        franchise_title=franchise_title,
                        disc_index=disc.disc_index,
                        current_filename=ep.filename,
                        current_windows_path=win_file,
                        current_path_length=len(win_file),
                        proposed_filename=proposed_name,
                        proposed_windows_path=proposed_win,
                        proposed_path_length=len(proposed_win),
                        max_allowed_length=CDBURNERXP_MAX_PATH,
                        can_auto_shorten=True,
                        reason=None,
                    )
                )

    return issues


def _is_under_any(path: Path, roots: list[Path]) -> bool:
    resolved = path.resolve()
    for root in roots:
        try:
            resolved.relative_to(root.resolve())
            return True
        except ValueError:
            continue
    return False


def rename_library_episodes(
    items: list[tuple[str, str]],
    library: LibraryIndex,
    allowed_roots: list[Path],
) -> tuple[list[dict[str, str | None]], list[str]]:
    """
    Safely rename explicitly approved episode files in-place inside their current directory.
    Never moves across directories, never overwrites existing siblings, and never escapes allowed_roots.
    """
    ep_lookup: dict[str, EpisodeItem] = {
        ep.id: ep
        for fr in library.franchises
        for s in fr.seasons
        for ep in s.episodes
    }

    outcomes: list[dict[str, str | None]] = []
    errors: list[str] = []

    for episode_id, raw_new_name in items:
        ep = ep_lookup.get(episode_id)
        if ep is None:
            msg = f"Episode '{episode_id}' not found in library."
            errors.append(msg)
            outcomes.append(
                {
                    "old_episode_id": episode_id,
                    "new_episode_id": episode_id,
                    "old_filename": "",
                    "new_filename": raw_new_name,
                    "container_dir": "",
                    "status": "error",
                    "message": msg,
                }
            )
            continue

        new_name = raw_new_name.strip()
        if (
            not new_name
            or new_name in {".", ".."}
            or Path(new_name).name != new_name
            or "/" in new_name
            or "\\" in new_name
            or _RE_ILLEGAL_WIN_CHARS.search(new_name)
        ):
            msg = f"Invalid filename '{raw_new_name}'."
            errors.append(msg)
            outcomes.append(
                {
                    "old_episode_id": episode_id,
                    "new_episode_id": episode_id,
                    "old_filename": ep.filename,
                    "new_filename": raw_new_name,
                    "container_dir": str(Path(ep.container_path).parent),
                    "status": "error",
                    "message": msg,
                }
            )
            continue

        if Path(new_name).suffix.lower() not in VIDEO_EXTENSIONS:
            msg = f"Filename '{new_name}' must keep a supported video extension."
            errors.append(msg)
            outcomes.append(
                {
                    "old_episode_id": episode_id,
                    "new_episode_id": episode_id,
                    "old_filename": ep.filename,
                    "new_filename": new_name,
                    "container_dir": str(Path(ep.container_path).parent),
                    "status": "error",
                    "message": msg,
                }
            )
            continue

        src = Path(ep.container_path).resolve()
        if not _is_under_any(src, allowed_roots) or not src.is_file():
            msg = f"Source file '{ep.filename}' is missing or outside configured anime roots."
            errors.append(msg)
            outcomes.append(
                {
                    "old_episode_id": episode_id,
                    "new_episode_id": episode_id,
                    "old_filename": ep.filename,
                    "new_filename": new_name,
                    "container_dir": str(src.parent),
                    "status": "error",
                    "message": msg,
                }
            )
            continue

        if src.name == new_name:
            outcomes.append(
                {
                    "old_episode_id": episode_id,
                    "new_episode_id": episode_id,
                    "old_filename": ep.filename,
                    "new_filename": new_name,
                    "container_dir": str(src.parent),
                    "status": "skipped",
                    "message": "Filename unchanged.",
                }
            )
            continue

        dst = src.parent / new_name
        sibling_collision = False
        try:
            for sib in src.parent.iterdir():
                if sib.name.lower() == new_name.lower() and sib.resolve() != src:
                    sibling_collision = True
                    break
        except OSError:
            pass

        if sibling_collision or (dst.exists() and dst.resolve() != src):
            msg = f"Cannot rename '{ep.filename}' to '{new_name}': target already exists."
            errors.append(msg)
            outcomes.append(
                {
                    "old_episode_id": episode_id,
                    "new_episode_id": episode_id,
                    "old_filename": ep.filename,
                    "new_filename": new_name,
                    "container_dir": str(src.parent),
                    "status": "error",
                    "message": msg,
                }
            )
            continue

        try:
            src.rename(dst)
        except OSError as exc:
            msg = f"Could not rename '{ep.filename}': {exc}"
            errors.append(msg)
            outcomes.append(
                {
                    "old_episode_id": episode_id,
                    "new_episode_id": episode_id,
                    "old_filename": ep.filename,
                    "new_filename": new_name,
                    "container_dir": str(src.parent),
                    "status": "error",
                    "message": msg,
                }
            )
            continue

        outcomes.append(
            {
                "old_episode_id": episode_id,
                "new_episode_id": episode_id,  # updated after rescan
                "old_filename": ep.filename,
                "new_filename": new_name,
                "container_dir": str(src.parent.resolve()),
                "status": "renamed",
                "message": None,
            }
        )

    return outcomes, errors
