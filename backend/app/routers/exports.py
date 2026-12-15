from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.config import resolve_non_destructive_cd_target_any
from app.deps import AppContainer, get_container
from app.models.cover import CoverConfig
from app.models.library import LibraryIndex
from app.models.planner import BurnPlan, PlannedDisc
from app.services.dxp_generator import generate_plan_dxp_files, sanitize_windows_filename
from app.services.etdx_generator import (
    build_default_cover_config,
    build_etdx_filename,
    generate_etdx_bytes,
)

router = APIRouter(prefix="/api/export", tags=["exports"])

_KIND_PRIORITY = {"season": 0, "movie": 1, "ova": 2, "special": 3}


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
    job_name: str | None = None
    save_to_cd_folder: bool | None = None


class ExportEtdxRequest(BaseModel):
    plan: BurnPlan
    covers: list[CoverConfig] = Field(default_factory=list)
    job_name: str | None = None
    save_to_cd_folder: bool | None = None


def _resolve_disc_cd_target_dir(disc: PlannedDisc, library: LibraryIndex) -> Path | None:
    """Pick the first anime on `disc` and return its first/lowest season directory."""
    if not disc.segments:
        return None
    first_fid = disc.distinct_franchises[0] if disc.distinct_franchises else disc.segments[0].franchise_id
    franchise = next((f for f in library.franchises if f.id == first_fid), None)
    if franchise:
        non_empty = [s for s in franchise.seasons if not s.is_empty] or list(franchise.seasons)
        if non_empty:
            lowest = min(
                non_empty,
                key=lambda s: (_KIND_PRIORITY.get(s.kind, 9), s.season_number, s.folder_name.lower()),
            )
            return Path(lowest.container_dir)

    matching_segs = [s for s in disc.segments if s.franchise_id == first_fid] or list(disc.segments)
    lowest_seg = min(
        matching_segs,
        key=lambda s: (_KIND_PRIORITY.get(s.kind, 9), s.season_number, s.season_folder_name.lower()),
    )
    return Path(lowest_seg.season_container_dir)


def _try_write_export_to_cd(
    container: AppContainer,
    disc: PlannedDisc,
    library: LibraryIndex,
    filename: str,
    content: bytes,
    cd_written: list[str],
    warnings: list[str],
) -> None:
    target_dir = _resolve_disc_cd_target_dir(disc, library)
    if target_dir is None:
        return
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
            return
        if not target.exists():
            target.write_bytes(content)
            cd_written.append(str(target))
    except OSError as exc:
        warnings.append(
            f"Skipped cd/ write for {filename} (mount may be read-only :ro): {exc}"
        )


def _make_job_dir(export_root: Path, job_name: str | None) -> tuple[str, Path]:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = sanitize_windows_filename(job_name or f"burn_job_{stamp}", max_len=64).replace(" ", "_")
    job_id = f"{base}_{stamp}" if job_name else base
    out_dir = export_root / job_id
    out_dir.mkdir(parents=True, exist_ok=True)
    return (job_id, out_dir)


@router.post("/dxp", response_model=ExportResponse)
def export_dxp_only(
    payload: ExportDxpRequest,
    container: AppContainer = Depends(get_container),
) -> ExportResponse:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()
    save_cd = settings.save_exports_to_cd_folder if payload.save_to_cd_folder is None else payload.save_to_cd_folder
    job_id, out_dir = _make_job_dir(container.export_root, payload.job_name)

    dxp_files = generate_plan_dxp_files(
        plan=payload.plan,
        container_root=lib.container_root,
        windows_root=settings.windows_host_root,
        flatten_release_subfolders=settings.flatten_release_subfolders,
    )
    active_discs = [d for d in payload.plan.discs if d.segments]

    infos: list[ExportedFileInfo] = []
    cd_written: list[str] = []
    warnings: list[str] = []
    for disc, (fname, content) in zip(active_discs, dxp_files):
        (out_dir / fname).write_bytes(content)
        if save_cd:
            _try_write_export_to_cd(container, disc, lib, fname, content, cd_written, warnings)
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
            _try_write_export_to_cd(container, disc, lib, fname, content, cd_written, warnings)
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

    dxp_files = generate_plan_dxp_files(
        plan=payload.plan,
        container_root=lib.container_root,
        windows_root=settings.windows_host_root,
        flatten_release_subfolders=settings.flatten_release_subfolders,
    )
    active_discs = [d for d in payload.plan.discs if d.segments]

    cover_map = {c.disc_index: c for c in payload.covers}
    total_discs = len(payload.plan.discs)
    etdx_files: list[tuple[PlannedDisc, str, bytes]] = []
    used_names: set[str] = set()

    for disc in active_discs:
        cover = cover_map.get(disc.disc_index) or build_default_cover_config(disc, lib, settings)
        fname = build_etdx_filename(disc, total_discs, lib)
        if fname in used_names:
            fname = f"{fname[:-5]}_disc{disc.disc_index}.etdx"
        used_names.add(fname)
        etdx_files.append((disc, fname, generate_etdx_bytes(cover)))

    infos: list[ExportedFileInfo] = []
    cd_written: list[str] = []
    warnings: list[str] = []
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for disc, (fname, content) in zip(active_discs, dxp_files):
            (out_dir / fname).write_bytes(content)
            zf.writestr(fname, content)
            if save_cd:
                _try_write_export_to_cd(container, disc, lib, fname, content, cd_written, warnings)
            infos.append(
                ExportedFileInfo(
                    filename=fname,
                    kind="dxp",
                    size_bytes=len(content),
                    download_url=f"/api/export/download/{job_id}/{fname}",
                )
            )
        for disc, fname, content in etdx_files:
            (out_dir / fname).write_bytes(content)
            zf.writestr(fname, content)
            if save_cd:
                _try_write_export_to_cd(container, disc, lib, fname, content, cd_written, warnings)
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
