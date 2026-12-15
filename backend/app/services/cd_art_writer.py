from __future__ import annotations

import io
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from PIL import Image

from app.config import resolve_non_destructive_cd_target_any
from app.models.cover import CoverConfig
from app.models.library import LibraryIndex
from app.models.planner import PlannedDisc
from app.services.dxp_generator import sanitize_windows_filename
from app.services.etdx_generator import BD_BADGE_TOKEN, SD_BADGE_TOKEN

if TYPE_CHECKING:
    from app.deps import AppContainer

_KIND_PRIORITY = {"season": 0, "movie": 1, "ova": 2, "special": 3}
_BADGE_TOKENS = {BD_BADGE_TOKEN, SD_BADGE_TOKEN}


def resolve_franchise_lowest_dir(
    franchise_id: str,
    library: LibraryIndex,
    disc: PlannedDisc | None = None,
) -> Path | None:
    """Return the lowest season directory path for a given franchise."""
    franchise = next((f for f in library.franchises if f.id == franchise_id), None)
    if franchise:
        non_empty = [s for s in franchise.seasons if not s.is_empty] or list(franchise.seasons)
        if non_empty:
            lowest = min(
                non_empty,
                key=lambda s: (_KIND_PRIORITY.get(s.kind, 9), s.season_number, s.folder_name.lower()),
            )
            return Path(lowest.container_dir)

    if disc and disc.segments:
        matching = [s for s in disc.segments if s.franchise_id == franchise_id] or list(disc.segments)
        lowest_seg = min(
            matching,
            key=lambda s: (_KIND_PRIORITY.get(s.kind, 9), s.season_number, s.season_folder_name.lower()),
        )
        return Path(lowest_seg.season_container_dir)
    return None


def resolve_disc_cd_target_dir(disc: PlannedDisc, library: LibraryIndex) -> Path | None:
    """Pick the first anime on `disc` and return its first/lowest season directory."""
    if not disc.segments:
        return None
    first_fid = disc.distinct_franchises[0] if disc.distinct_franchises else disc.segments[0].franchise_id
    return resolve_franchise_lowest_dir(first_fid, library, disc=disc)


def try_write_export_to_cd(
    container: AppContainer,
    target_dir: Path,
    filename: str,
    content: bytes,
    cd_written: list[str],
    warnings: list[str],
) -> Path | None:
    """Write an exported `.dxp`, `.etdx`, or `.png` file additively into `<target_dir>/cd/`."""
    try:
        target = resolve_non_destructive_cd_target_any(
            container.get_allowed_anime_roots(),
            target_dir,
            filename,
        )
        if target is None:
            warnings.append(
                f"Skipped cd/ write for {filename}: '{target_dir}' is outside configured anime roots."
            )
            return None
        if not target.exists():
            target.write_bytes(content)
            cd_written.append(str(target))
        return target
    except OSError as exc:
        warnings.append(
            f"Skipped cd/ write for {filename} (mount may be read-only :ro): {exc}"
        )
        return None


def _normalize_image_bytes(src_path: Path, target_kind: Literal["bg", "logo"]) -> bytes:
    suffix = src_path.suffix.lower()
    if target_kind == "bg" and suffix in {".jpg", ".jpeg"}:
        return src_path.read_bytes()
    if target_kind == "logo" and suffix == ".png":
        return src_path.read_bytes()
    with Image.open(src_path) as img:
        buf = io.BytesIO()
        if target_kind == "logo":
            img.convert("RGBA").save(buf, format="PNG")
        else:
            img.convert("RGB").save(buf, format="JPEG", quality=92)
        return buf.getvalue()


def try_write_disc_artwork_to_cd(
    container: AppContainer,
    target_dir: Path,
    library: LibraryIndex,
    disc: PlannedDisc | None = None,
    cover: CoverConfig | None = None,
    cd_written: list[str] | None = None,
    warnings: list[str] | None = None,
    written_keys: set[tuple[str, str]] | None = None,
) -> list[str]:
    """
    Copy active poster (.jpg) and logo (.png) artwork for all anime featured on a disc/cover
    additively into `<target_dir>/cd/`, without overwriting existing files or duplicating
    artwork that already lives inside that same `cd/` folder.
    """
    out_written = cd_written if cd_written is not None else []
    out_warnings = warnings if warnings is not None else []
    seen = written_keys if written_keys is not None else set()

    fids: list[str] = []
    if disc:
        fids.extend(disc.distinct_franchises or [s.franchise_id for s in disc.segments])
    if cover:
        fids.extend(cover.featured_franchise_ids)
        for p in cover.photos:
            if p.franchise_id and p.role != "badge":
                fids.append(p.franchise_id)
    ordered_fids = list(dict.fromkeys(fid for fid in fids if fid))
    if not ordered_fids:
        return []

    franchise_by_id = {f.id: f for f in library.franchises}
    path_to_fid: dict[str, str] = {}
    for fr in library.franchises:
        for s in fr.seasons:
            if s.artwork.background_jpg:
                path_to_fid[str(Path(s.artwork.background_jpg))] = fr.id
            if s.artwork.logo_png:
                path_to_fid[str(Path(s.artwork.logo_png))] = fr.id

    collected: dict[tuple[str, Literal["bg", "logo"]], Path] = {}

    if cover:
        for photo in cover.photos:
            if photo.role == "badge" or photo.image_path in _BADGE_TOKENS:
                continue
            if photo.role == "background" and photo.image_path.startswith("__COLLAGE__:"):
                raw_paths = [p for p in photo.image_path[len("__COLLAGE__:") :].split("|") if p]
                for idx, rp in enumerate(raw_paths):
                    src = Path(rp)
                    if not src.is_file():
                        continue
                    fid = path_to_fid.get(str(src)) or (
                        ordered_fids[idx] if idx < len(ordered_fids) else ordered_fids[0]
                    )
                    collected.setdefault((fid, "bg"), src)
                continue

            if not photo.image_path:
                continue
            src = Path(photo.image_path)
            if not src.is_file():
                continue
            fid = photo.franchise_id or path_to_fid.get(str(src)) or ordered_fids[0]
            kind: Literal["bg", "logo"] = "bg" if photo.role == "background" else "logo"
            collected.setdefault((fid, kind), src)

    # Supplement any featured anime's missing poster/logo from library seasons
    disc_season_ids_by_fid: dict[str, list[str]] = {}
    if disc:
        for seg in disc.segments:
            disc_season_ids_by_fid.setdefault(seg.franchise_id, []).append(seg.season_id)

    for fid in ordered_fids:
        fr = franchise_by_id.get(fid)
        if fr is None:
            continue
        pref_sids = set(disc_season_ids_by_fid.get(fid, []))
        ordered_seasons = (
            [s for s in fr.seasons if s.id in pref_sids] + [s for s in fr.seasons if s.id not in pref_sids]
            if pref_sids
            else list(fr.seasons)
        )
        if (fid, "bg") not in collected:
            for s in ordered_seasons:
                if s.artwork.background_jpg and Path(s.artwork.background_jpg).is_file():
                    collected[(fid, "bg")] = Path(s.artwork.background_jpg)
                    break
        if (fid, "logo") not in collected:
            for s in ordered_seasons:
                if s.artwork.logo_png and Path(s.artwork.logo_png).is_file():
                    collected[(fid, "logo")] = Path(s.artwork.logo_png)
                    break

    cd_dir = target_dir / "cd"
    newly_written: list[str] = []
    for fid in ordered_fids:
        fr = franchise_by_id.get(fid)
        title = fr.primary_title if fr else fid
        slug = sanitize_windows_filename(title, max_len=60)
        for kind in ("bg", "logo"):
            src_path = collected.get((fid, kind))
            if src_path is None or not src_path.is_file():
                continue
            desired_name = f"{slug}.jpg" if kind == "bg" else f"{slug}.png"
            key = (str(target_dir), desired_name.lower())
            if key in seen:
                continue
            seen.add(key)

            try:
                if src_path.resolve().parent == cd_dir.resolve():
                    continue
                if (cd_dir / desired_name).exists():
                    continue
                payload = _normalize_image_bytes(src_path, kind)
                target = resolve_non_destructive_cd_target_any(
                    container.get_allowed_anime_roots(),
                    target_dir,
                    desired_name,
                )
                if target is None:
                    out_warnings.append(
                        f"Skipped cd/ art write for {desired_name}: '{target_dir}' is outside configured anime roots."
                    )
                    continue
                if not target.exists():
                    target.write_bytes(payload)
                    target_str = str(target)
                    out_written.append(target_str)
                    newly_written.append(target_str)
            except OSError as exc:
                out_warnings.append(
                    f"Skipped cd/ art write for {desired_name} (mount may be read-only :ro): {exc}"
                )
    return newly_written
