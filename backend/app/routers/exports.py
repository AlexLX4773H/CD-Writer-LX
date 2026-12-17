from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.deps import AppContainer, get_container
from app.models.cover import CoverConfig
from app.models.library import LibraryIndex
from app.models.planner import BurnPlan, PlannedDisc
from app.services.cd_art_writer import (
    resolve_disc_cd_target_dir,
    try_write_disc_artwork_to_cd,
    try_write_export_to_cd,
)
from app.services.dxp_generator import (
    CDBURNERXP_MAX_PATH,
    cd_dxp_filename_limit,
    generate_plan_dxp_files,
    sanitize_windows_filename,
    to_windows_path,
)
from app.services.etdx_generator import (
    build_default_cover_config,
    build_etdx_filename,
    generate_etdx_bytes,
)

router = APIRouter(prefix="/api/export", tags=["exports"])


class ExportedFileInfo(BaseModel):
    filename: str
    kind: str
    size_bytes: int
    download_url: str


class ExportResponse(BaseModel):
    job_id: str
    export_dir: str
    files: list[ExportedFileInfo] = Field(default_factory=list)
    bundle_download_url: str | None = None
    cd_written_paths: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ExportDxpRequest(BaseModel):
    plan: BurnPlan
    covers: list[CoverConfig] = Field(default_factory=list)
    job_name: str | None = None
    save_to_cd_folder: bool | None = None


class ExportEtdxRequest(BaseModel):
    plan: BurnPlan
    covers: list[CoverConfig] = Field(default_factory=list)
    job_name: str | None = None
    save_to_cd_folder: bool | None = None


def _make_job_dir(export_root: Path, job_name: str | None) -> tuple[str, Path]:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = sanitize_windows_filename(job_name or f"burn_job_{stamp}", max_len=64).replace(" ", "_")
    job_id = f"{base}_{stamp}" if job_name else base
    out_dir = export_root / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    return (job_id, out_dir)


def _windows_cd_dir(
    disc: PlannedDisc,
    library: LibraryIndex,
    container_root: str,
    windows_root: str,
) -> str | None:
    """Windows path of the show `cd` folder CDBurnerXP will open the `.dxp` from."""
    target = resolve_disc_cd_target_dir(disc, library)
    if target is None or not disc.segments:
        return None
    target_norm = str(target).replace("\\", "/").rstrip("/")
    seg = disc.segments[0]
    for candidate in disc.segments:
        if candidate.season_container_dir.replace("\\", "/").rstrip("/") == target_norm:
            seg = candidate
            break
    c_root = seg.source_container_root or container_root
    w_root = seg.source_windows_root or windows_root
    return to_windows_path(target_norm, c_root, w_root) + "\\cd"


def _dxp_filename_limits(
    plan: BurnPlan,
    library: LibraryIndex,
    container_root: str,
    windows_root: str,
    save_cd: bool,
    warnings: list[str],
) -> tuple[dict[int, int], set[int]]:
    """Cap each disc's `.dxp` name to the `cd` folder path budget. Discs that cannot fit are skipped."""
    limits: dict[int, int] = {}
    skip_cd: set[int] = set()
    total = len(plan.discs)
    for disc in plan.discs:
        if not disc.segments:
            continue
        cd_dir = _windows_cd_dir(disc, library, container_root, windows_root)
        if cd_dir is None:
            continue
        limit = cd_dxp_filename_limit(cd_dir, disc.disc_index, total)
        if limit is None:
            skip_cd.add(disc.disc_index)
            if save_cd:
                warnings.append(
                    f"Skipped cd/ write for disc {disc.disc_index}: '{cd_dir}' is too deep for "
                    f"CDBurnerXP (max path {CDBURNERXP_MAX_PATH} characters)."
                )
            continue
        limits[disc.disc_index] = limit
    return limits, skip_cd


def _cd_dxp_path_fits(cd_dir: str, filename: str) -> bool:
    return len(cd_dir.rstrip("\\")) + 1 + len(filename) <= CDBURNERXP_MAX_PATH


def _write_dxp_to_cd(
    container: AppContainer,
    disc: PlannedDisc,
    library: LibraryIndex,
    container_root: str,
    windows_root: str,
    filename: str,
    content: bytes,
    skip_cd: set[int],
    cd_written: list[str],
    warnings: list[str],
) -> None:
    if disc.disc_index in skip_cd:
        return
    target_dir = resolve_disc_cd_target_dir(disc, library)
    if target_dir is None:
        return
    cd_dir = _windows_cd_dir(disc, library, container_root, windows_root)
    if cd_dir is not None and not _cd_dxp_path_fits(cd_dir, filename):
        warnings.append(
            f"Skipped cd/ write for {filename}: the path would exceed CDBurnerXP's "
            f"{CDBURNERXP_MAX_PATH}-character limit."
        )
        return
    try_write_export_to_cd(container, target_dir, filename, content, cd_written, warnings)


@router.post("/dxp", response_model=ExportResponse)
def export_dxp_only(
    payload: ExportDxpRequest,
    container: AppContainer = Depends(get_container),
) -> ExportResponse:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()
    save_cd = settings.save_exports_to_cd_folder if payload.save_to_cd_folder is None else payload.save_to_cd_folder
    job_id, out_dir = _make_job_dir(container.export_root, payload.job_name)

    infos: list[ExportedFileInfo] = []
    cd_written: list[str] = []
    warnings: list[str] = []
    limits, skip_cd = _dxp_filename_limits(
        payload.plan, lib, lib.container_root, settings.windows_host_root, save_cd, warnings
    )
    dxp_files = generate_plan_dxp_files(
        plan=payload.plan,
        container_root=lib.container_root,
        windows_root=settings.windows_host_root,
        flatten_release_subfolders=settings.flatten_release_subfolders,
        max_filename_lengths=limits,
    )
    active_discs = [d for d in payload.plan.discs if d.segments]
    cover_map = {c.disc_index: c for c in payload.covers}
    written_art_keys: set[tuple[str, str]] = set()

    for disc, (fname, content) in zip(active_discs, dxp_files):
        (out_dir / fname).write_bytes(content)
        if save_cd:
            _write_dxp_to_cd(
                container,
                disc,
                lib,
                lib.container_root,
                settings.windows_host_root,
                fname,
                content,
                skip_cd,
                cd_written,
                warnings,
            )
            target_dir = resolve_disc_cd_target_dir(disc, lib)
            if target_dir is not None:
                try_write_disc_artwork_to_cd(
                    container=container,
                    target_dir=target_dir,
                    library=lib,
                    disc=disc,
                    cover=cover_map.get(disc.disc_index),
                    cd_written=cd_written,
                    warnings=warnings,
                    written_keys=written_art_keys,
                )
        infos.append(
            ExportedFileInfo(
                filename=fname,
                kind="dxp",
                size_bytes=len(content),
                download_url=f"/api/export/download/{job_id}/{fname}",
            )
        )
    return ExportResponse(
        job_id=job_id,
        export_dir=str(out_dir),
        files=infos,
        cd_written_paths=cd_written,
        warnings=warnings,
    )


@router.post("/etdx", response_model=ExportResponse)
def export_etdx_only(
    payload: ExportEtdxRequest,
    container: AppContainer = Depends(get_container),
) -> ExportResponse:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()
    save_cd = settings.save_exports_to_cd_folder if payload.save_to_cd_folder is None else payload.save_to_cd_folder
    job_id, out_dir = _make_job_dir(container.export_root, payload.job_name)

    cover_map = {c.disc_index: c for c in payload.covers}
    total_discs = len(payload.plan.discs)
    infos: list[ExportedFileInfo] = []
    cd_written: list[str] = []
    warnings: list[str] = []
    used_names: set[str] = set()
    written_art_keys: set[tuple[str, str]] = set()

    for disc in payload.plan.discs:
        if not disc.segments:
            continue
        cover = cover_map.get(disc.disc_index) or build_default_cover_config(disc, lib, settings)
        fname = build_etdx_filename(disc, total_discs, lib)
        if fname in used_names:
            fname = f"{fname[:-5]}_disc{disc.disc_index}.etdx"
        used_names.add(fname)
        content = generate_etdx_bytes(cover)
        (out_dir / fname).write_bytes(content)
        if save_cd:
            target_dir = resolve_disc_cd_target_dir(disc, lib)
            if target_dir is not None:
                try_write_export_to_cd(container, target_dir, fname, content, cd_written, warnings)
                try_write_disc_artwork_to_cd(
                    container=container,
                    target_dir=target_dir,
                    library=lib,
                    disc=disc,
                    cover=cover,
                    cd_written=cd_written,
                    warnings=warnings,
                    written_keys=written_art_keys,
                )
        infos.append(
            ExportedFileInfo(
                filename=fname,
                kind="etdx",
                size_bytes=len(content),
                download_url=f"/api/export/download/{job_id}/{fname}",
            )
        )

    return ExportResponse(
        job_id=job_id,
        export_dir=str(out_dir),
        files=infos,
        cd_written_paths=cd_written,
        warnings=warnings,
    )


@router.post("/bundle", response_model=ExportResponse)
def export_bundle(
    payload: ExportEtdxRequest,
    container: AppContainer = Depends(get_container),
) -> ExportResponse:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()
    save_cd = settings.save_exports_to_cd_folder if payload.save_to_cd_folder is None else payload.save_to_cd_folder
    job_id, out_dir = _make_job_dir(container.export_root, payload.job_name)

    infos: list[ExportedFileInfo] = []
    cd_written: list[str] = []
    warnings: list[str] = []
    limits, skip_cd = _dxp_filename_limits(
        payload.plan, lib, lib.container_root, settings.windows_host_root, save_cd, warnings
    )
    dxp_files = generate_plan_dxp_files(
        plan=payload.plan,
        container_root=lib.container_root,
        windows_root=settings.windows_host_root,
        flatten_release_subfolders=settings.flatten_release_subfolders,
        max_filename_lengths=limits,
    )
    active_discs = [d for d in payload.plan.discs if d.segments]

    cover_map = {c.disc_index: c for c in payload.covers}
    total_discs = len(payload.plan.discs)
    etdx_files: list[tuple[PlannedDisc, CoverConfig, str, bytes]] = []
    used_names: set[str] = set()

    for disc in active_discs:
        cover = cover_map.get(disc.disc_index) or build_default_cover_config(disc, lib, settings)
        fname = build_etdx_filename(disc, total_discs, lib)
        if fname in used_names:
            fname = f"{fname[:-5]}_disc{disc.disc_index}.etdx"
        used_names.add(fname)
        etdx_files.append((disc, cover, fname, generate_etdx_bytes(cover)))

    written_art_keys: set[tuple[str, str]] = set()
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for disc, (fname, content) in zip(active_discs, dxp_files):
            (out_dir / fname).write_bytes(content)
            zf.writestr(fname, content)
            if save_cd:
                _write_dxp_to_cd(
                    container,
                    disc,
                    lib,
                    lib.container_root,
                    settings.windows_host_root,
                    fname,
                    content,
                    skip_cd,
                    cd_written,
                    warnings,
                )
            infos.append(
                ExportedFileInfo(
                    filename=fname,
                    kind="dxp",
                    size_bytes=len(content),
                    download_url=f"/api/export/download/{job_id}/{fname}",
                )
            )
        for disc, cover, fname, content in etdx_files:
            (out_dir / fname).write_bytes(content)
            zf.writestr(fname, content)
            if save_cd:
                target_dir = resolve_disc_cd_target_dir(disc, lib)
                if target_dir is not None:
                    try_write_export_to_cd(container, target_dir, fname, content, cd_written, warnings)
                    try_write_disc_artwork_to_cd(
                        container=container,
                        target_dir=target_dir,
                        library=lib,
                        disc=disc,
                        cover=cover,
                        cd_written=cd_written,
                        warnings=warnings,
                        written_keys=written_art_keys,
                    )
            infos.append(
                ExportedFileInfo(
                    filename=fname,
                    kind="etdx",
                    size_bytes=len(content),
                    download_url=f"/api/export/download/{job_id}/{fname}",
                )
            )

    zip_name = f"{job_id}.zip"
    (out_dir / zip_name).write_bytes(zip_buf.getvalue())

    return ExportResponse(
        job_id=job_id,
        export_dir=str(out_dir),
        files=infos,
        bundle_download_url=f"/api/export/download/{job_id}/{zip_name}",
        cd_written_paths=cd_written,
        warnings=warnings,
    )


@router.get("/download/{job_id}/{filename}")
def download_exported_file(
    job_id: str,
    filename: str,
    container: AppContainer = Depends(get_container),
) -> FileResponse:
    safe_job = Path(job_id).name
    safe_name = Path(filename).name
    target = (container.export_root / safe_job / safe_name).resolve()
    try:
        target.relative_to(container.export_root.resolve())
    except ValueError:
        raise HTTPException(status_code=403, detail="Invalid export path")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Exported file not found")
    return FileResponse(path=target, filename=safe_name)
