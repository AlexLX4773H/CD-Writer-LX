from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from PIL import Image, ImageOps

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
    """Return baseline RGB JPEG (for bg) or RGBA PNG (for logo) bytes, avoiding unnecessary recompression."""
    raw = src_path.read_bytes()
    with Image.open(io.BytesIO(raw)) as img:
        if target_kind == "logo":
            if img.format == "PNG" and img.mode == "RGBA":
                return raw
            buf = io.BytesIO()
            ImageOps.exif_transpose(img).convert("RGBA").save(buf, format="PNG")
            return buf.getvalue()

        is_progressive = bool(img.info.get("progressive") or img.info.get("progression"))
        if img.format == "JPEG" and img.mode == "RGB" and not is_progressive:
            return raw
        buf = io.BytesIO()
        ImageOps.exif_transpose(img).convert("RGB").save(buf, format="JPEG", quality=95, subsampling=0)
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

    collected: dict[tuple[str, Literal["bg", "logo"]], list[Path]] = {}
    collected_resolved: dict[tuple[str, Literal["bg", "logo"]], set[Path]] = {}

    def _append_unique(fid: str, kind: Literal["bg", "logo"], path_str: str | None) -> None:
        if not fid or not path_str or path_str in _BADGE_TOKENS or path_str.startswith("__COLLAGE__:"):
            return
        src = Path(path_str)
        if not src.is_file():
            return
        resolved = src.resolve()
        seen_paths = collected_resolved.setdefault((fid, kind), set())
        if resolved in seen_paths:
            return
        seen_paths.add(resolved)
        collected.setdefault((fid, kind), []).append(src)

    if cover:
        for photo in cover.photos:
            if photo.role == "badge" or photo.image_path in _BADGE_TOKENS:
                continue
            if photo.role == "background" and photo.image_path.startswith("__COLLAGE__:"):
                raw_paths = [p for p in photo.image_path[len("__COLLAGE__:") :].split("|") if p]
                for idx, rp in enumerate(raw_paths):
                    fid = path_to_fid.get(str(Path(rp))) or (
                        ordered_fids[idx] if idx < len(ordered_fids) else ordered_fids[0]
                    )
                    _append_unique(fid, "bg", rp)
                continue

            if not photo.image_path:
                continue
            fid = photo.franchise_id or path_to_fid.get(str(Path(photo.image_path))) or ordered_fids[0]
            kind: Literal["bg", "logo"] = "bg" if photo.role == "background" else "logo"
            _append_unique(fid, kind, photo.image_path)

    # Collect all active and saved variant posters/logos from library seasons for every featured anime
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
        for s in ordered_seasons:
            _append_unique(fid, "bg", s.artwork.background_jpg)
            for vp in s.artwork.saved_posters:
                _append_unique(fid, "bg", vp)
            _append_unique(fid, "logo", s.artwork.logo_png)
            for vp in s.artwork.saved_logos:
                _append_unique(fid, "logo", vp)

    cd_dir = target_dir / "cd"
    existing_hashes: set[str] = set()
    if cd_dir.is_dir():
        for existing_file in cd_dir.iterdir():
            if existing_file.is_file() and existing_file.suffix.lower() in {".jpg", ".jpeg", ".png"}:
                try:
                    existing_hashes.add(hashlib.sha256(existing_file.read_bytes()).hexdigest())
                except OSError:
                    pass

    newly_written: list[str] = []
    for fid in ordered_fids:
        fr = franchise_by_id.get(fid)
        title = fr.primary_title if fr else fid
        slug = sanitize_windows_filename(title, max_len=60)
        for kind in ("bg", "logo"):
            desired_name = f"{slug}.jpg" if kind == "bg" else f"{slug}.png"
            for src_path in collected.get((fid, kind), []):
                if not src_path.is_file():
                    continue
                try:
                    if cd_dir.exists() and src_path.resolve().parent == cd_dir.resolve():
                        continue
                    src_key = (str(target_dir), f"src:{src_path.resolve()}".lower())
                    if src_key in seen:
                        continue

                    payload = _normalize_image_bytes(src_path, kind)
                    digest = hashlib.sha256(payload).hexdigest()
                    hash_key = (str(target_dir), f"sha256:{digest}")
                    if digest in existing_hashes or hash_key in seen:
                        seen.add(src_key)
                        continue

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
                        existing_hashes.add(digest)
                        seen.add(src_key)
                        seen.add(hash_key)
                except OSError as exc:
                    out_warnings.append(
                        f"Skipped cd/ art write for {desired_name} (mount may be read-only :ro): {exc}"
                    )
    return newly_written
