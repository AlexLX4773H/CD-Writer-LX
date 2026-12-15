from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.db.store import SettingsPublicResponse, SettingsUpdateRequest
from app.deps import AppContainer, get_container

router = APIRouter(prefix="/api/settings", tags=["settings"])


class RootStorageStat(BaseModel):
    id: str
    label: str
    container_path: str
    windows_host_root: str
    enabled: bool
    exists: bool
    writable: bool


class SettingsStatsResponse(BaseModel):
    cached_posters_count: int = 0
    cached_posters_bytes: int = 0
    cached_logos_count: int = 0
    cached_logos_bytes: int = 0
    cached_meta_count: int = 0
    cached_franchise_dirs: int = 0
    cached_season_dirs: int = 0
    artwork_cache_total_bytes: int = 0
    custom_art_files_count: int = 0
    custom_art_bytes: int = 0
    fribb_cache_present: bool = False
    fribb_cache_bytes: int = 0
    db_size_bytes: int = 0
    total_config_bytes: int = 0
    exports_job_count: int = 0
    exports_file_count: int = 0
    exports_total_bytes: int = 0
    total_franchises: int = 0
    total_seasons: int = 0
    total_episodes: int = 0
    total_library_bytes: int = 0
    franchises_full_art: int = 0
    franchises_partial_art: int = 0
    franchises_missing_art: int = 0
    seasons_local_cd_art: int = 0
    seasons_fetched_art: int = 0
    seasons_custom_art: int = 0
    uncensored_franchises_count: int = 0
    external_ids_mapped_count: int = 0
    saved_cover_overrides_count: int = 0
    roots: list[RootStorageStat] = Field(default_factory=list)


class ClearCacheRequest(BaseModel):
    include_custom_art: bool = False


class ClearCacheResponse(BaseModel):
    removed_files: int
    freed_bytes: int
    stats: SettingsStatsResponse


def _clear_config_subdir(config_root: Path, subdir_name: str) -> tuple[int, int]:
    """Safely clear a cached subdirectory strictly inside `config_root`."""
    base = config_root.resolve()
    target = (base / subdir_name).resolve()
    if target.parent != base:
        raise ValueError(f"Unsafe cache directory target: {target}")
    count, total_bytes = _walk_dir_stats(target)
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    return (count, total_bytes)


def _walk_dir_stats(root: Path) -> tuple[int, int]:
    """Return (file_count, total_bytes) recursively under root safely."""
    if not root.exists():
        return (0, 0)
    count = 0
    total = 0
    for path in root.rglob("*"):
        try:
            if path.is_file():
                count += 1
                total += path.stat().st_size
        except OSError:
            continue
    return (count, total)


@router.get("", response_model=SettingsPublicResponse)
def get_settings(container: AppContainer = Depends(get_container)) -> SettingsPublicResponse:
    return container.store.get_public_settings()


@router.put("", response_model=SettingsPublicResponse)
def update_settings(
    payload: SettingsUpdateRequest,
    container: AppContainer = Depends(get_container),
) -> SettingsPublicResponse:
    container.store.update_settings(payload)
    return container.store.get_public_settings()


@router.get("/stats", response_model=SettingsStatsResponse)
def get_settings_stats(container: AppContainer = Depends(get_container)) -> SettingsStatsResponse:
    artwork_root = container.config_root / "artwork"
    cached_posters_count = 0
    cached_posters_bytes = 0
    cached_logos_count = 0
    cached_logos_bytes = 0
    cached_meta_count = 0
    cached_franchise_dirs = 0
    cached_season_dirs = 0
    artwork_cache_total_bytes = 0

    if artwork_root.exists():
        try:
            franchise_dirs = [p for p in artwork_root.iterdir() if p.is_dir()]
        except OSError:
            franchise_dirs = []
        cached_franchise_dirs = len(franchise_dirs)
        for fdir in franchise_dirs:
            seasons_dir = fdir / "seasons"
            if seasons_dir.is_dir():
                try:
                    cached_season_dirs += sum(1 for s in seasons_dir.iterdir() if s.is_dir())
                except OSError:
                    pass
        for path in artwork_root.rglob("*"):
            try:
                if not path.is_file():
                    continue
                size = path.stat().st_size
                artwork_cache_total_bytes += size
                lname = path.name.lower()
                if lname.endswith((".jpg", ".jpeg")):
                    cached_posters_count += 1
                    cached_posters_bytes += size
                elif lname.endswith(".png"):
                    cached_logos_count += 1
                    cached_logos_bytes += size
                elif lname == "meta.json":
                    cached_meta_count += 1
            except OSError:
                continue

    custom_art_files_count, custom_art_bytes = _walk_dir_stats(container.config_root / "custom_art")
    fribb_file = container.config_root / "cache" / "anime-list-full.json"
    fribb_cache_present = fribb_file.is_file()
    fribb_cache_bytes = fribb_file.stat().st_size if fribb_cache_present else 0

    db_size_bytes = 0
    for suffix in ("app.db", "app.db-wal", "app.db-shm"):
        candidate = container.config_root / suffix
        if candidate.is_file():
            try:
                db_size_bytes += candidate.stat().st_size
            except OSError:
                pass

    _, total_config_bytes = _walk_dir_stats(container.config_root)

    exports_job_count = 0
    if container.export_root.exists():
        try:
            exports_job_count = sum(1 for p in container.export_root.iterdir() if p.is_dir())
        except OSError:
            exports_job_count = 0
    exports_file_count, exports_total_bytes = _walk_dir_stats(container.export_root)

    library = container.get_library(force_scan=False)
    total_franchises = len(library.franchises)
    total_seasons = sum(len(f.seasons) for f in library.franchises)
    total_episodes = sum(f.total_episodes for f in library.franchises)
    total_library_bytes = sum(f.total_size_bytes for f in library.franchises)
    franchises_full_art = sum(1 for f in library.franchises if f.has_poster and f.has_logo)
    franchises_partial_art = sum(
        1 for f in library.franchises if (f.has_poster or f.has_logo) and not (f.has_poster and f.has_logo)
    )
    franchises_missing_art = sum(1 for f in library.franchises if not f.has_poster and not f.has_logo)

    seasons_local_cd_art = 0
    seasons_fetched_art = 0
    seasons_custom_art = 0
    for franchise in library.franchises:
        for season in franchise.seasons:
            if season.artwork.inherited:
                continue
            src = season.artwork.source
            if src == "local_cd":
                seasons_local_cd_art += 1
            elif src in {"fetched_fanart", "fetched_tmdb", "fetched_anilist"}:
                seasons_fetched_art += 1
            elif src == "custom_upload":
                seasons_custom_art += 1

    uncensored_franchises_count = sum(1 for f in library.franchises if f.is_uncensored)
    db_stats = container.store.get_db_stats()

    root_stats: list[RootStorageStat] = []
    for root in container.get_effective_roots():
        root_path = Path(root.container_path)
        exists = root_path.exists() and root_path.is_dir()
        writable = bool(exists and os.access(root_path, os.W_OK))
        root_stats.append(
            RootStorageStat(
                id=root.id,
                label=root.label,
                container_path=root.container_path,
                windows_host_root=root.windows_host_root,
                enabled=root.enabled,
                exists=exists,
                writable=writable,
            )
        )

    return SettingsStatsResponse(
        cached_posters_count=cached_posters_count,
        cached_posters_bytes=cached_posters_bytes,
        cached_logos_count=cached_logos_count,
        cached_logos_bytes=cached_logos_bytes,
        cached_meta_count=cached_meta_count,
        cached_franchise_dirs=cached_franchise_dirs,
        cached_season_dirs=cached_season_dirs,
        artwork_cache_total_bytes=artwork_cache_total_bytes,
        custom_art_files_count=custom_art_files_count,
        custom_art_bytes=custom_art_bytes,
        fribb_cache_present=fribb_cache_present,
        fribb_cache_bytes=fribb_cache_bytes,
        db_size_bytes=db_size_bytes,
        total_config_bytes=total_config_bytes,
        exports_job_count=exports_job_count,
        exports_file_count=exports_file_count,
        exports_total_bytes=exports_total_bytes,
        total_franchises=total_franchises,
        total_seasons=total_seasons,
        total_episodes=total_episodes,
        total_library_bytes=total_library_bytes,
        franchises_full_art=franchises_full_art,
        franchises_partial_art=franchises_partial_art,
        franchises_missing_art=franchises_missing_art,
        seasons_local_cd_art=seasons_local_cd_art,
        seasons_fetched_art=seasons_fetched_art,
        seasons_custom_art=seasons_custom_art,
        uncensored_franchises_count=uncensored_franchises_count,
        external_ids_mapped_count=db_stats["external_ids_mapped_count"],
        saved_cover_overrides_count=db_stats["saved_cover_overrides_count"],
        roots=root_stats,
    )


@router.post("/cache/clear", response_model=ClearCacheResponse)
async def clear_artwork_cache(
    payload: ClearCacheRequest | None = None,
    container: AppContainer = Depends(get_container),
) -> ClearCacheResponse:
    req = payload or ClearCacheRequest()

    running_ids = [job.job_id for job in container.fetcher.list_jobs() if job.status == "running"]
    for job_id in running_ids:
        container.fetcher.cancel_job(job_id)
    if running_ids:
        await asyncio.sleep(0)

    removed_files, freed_bytes = _clear_config_subdir(container.config_root, "artwork")
    if req.include_custom_art:
        custom_count, custom_bytes = _clear_config_subdir(container.config_root, "custom_art")
        removed_files += custom_count
        freed_bytes += custom_bytes

    container.get_library(force_scan=True)
    stats = get_settings_stats(container)
    return ClearCacheResponse(
        removed_files=removed_files,
        freed_bytes=freed_bytes,
        stats=stats,
    )
