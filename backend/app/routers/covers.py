from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from app.config import resolve_non_destructive_cd_target_any
from app.deps import AppContainer, get_container
from app.models.cover import ColorPair, CoverConfig
from app.models.planner import PlannedDisc
from app.services.cd_art_writer import resolve_franchise_lowest_dir, try_write_disc_artwork_to_cd
from app.services.color_extractor import extract_colors_from_image
from app.services.dxp_generator import sanitize_windows_filename
from app.services.etdx_generator import (
    build_default_cover_config,
    get_bd_badge_path,
    get_sd_badge_path,
    render_disc_print_png,
)

router = APIRouter(prefix="/api/covers", tags=["covers"])


class DefaultCoverRequest(BaseModel):
    disc: PlannedDisc | None = None
    plan_id: str | None = None
    disc_index: int | None = None
    template_override: str | None = None
    reset: bool = False


@router.post("/default", response_model=CoverConfig)
def get_default_cover(
    payload: DefaultCoverRequest,
    container: AppContainer = Depends(get_container),
) -> CoverConfig:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()

    disc = payload.disc
    if disc is None and payload.plan_id and payload.disc_index is not None:
        plan = container.recent_plans.get(payload.plan_id)
        if plan:
            disc = next((d for d in plan.discs if d.disc_index == payload.disc_index), None)

    if disc is None:
        raise HTTPException(status_code=400, detail="Provide disc or valid plan_id + disc_index")

    if payload.reset and payload.plan_id:
        container.store.delete_cover_config(f"{payload.plan_id}:{disc.disc_index}")

    if payload.plan_id and payload.template_override is None and not payload.reset:
        saved = container.store.get_cover_config(f"{payload.plan_id}:{disc.disc_index}")
        if saved is not None:
            return saved

    return build_default_cover_config(
        disc=disc,
        library=lib,
        settings=settings,
        template_override=payload.template_override,
    )


@router.put("/{plan_id}/{disc_index}", response_model=CoverConfig)
def save_cover_override(
    plan_id: str,
    disc_index: int,
    cover: CoverConfig,
    container: AppContainer = Depends(get_container),
) -> CoverConfig:
    container.store.save_cover_config(f"{plan_id}:{disc_index}", cover)
    return cover


@router.delete("/{plan_id}/{disc_index}")
def delete_cover_override(
    plan_id: str,
    disc_index: int,
    container: AppContainer = Depends(get_container),
) -> dict[str, object]:
    container.store.delete_cover_config(f"{plan_id}:{disc_index}")
    return {"reset": True, "plan_id": plan_id, "disc_index": disc_index}


@router.get("/assets/bd-badge")
def get_bd_badge_asset() -> Response:
    bd_path = get_bd_badge_path()
    if bd_path is None or not bd_path.is_file():
        raise HTTPException(status_code=404, detail="Blu-ray badge asset not found")
    return Response(content=bd_path.read_bytes(), media_type="image/png")


@router.get("/assets/sd-badge")
def get_sd_badge_asset() -> Response:
    sd_path = get_sd_badge_path()
    if sd_path is None or not sd_path.is_file():
        raise HTTPException(status_code=404, detail="SD badge asset not found")
    return Response(content=sd_path.read_bytes(), media_type="image/png")


@router.get("/colors/{franchise_id}", response_model=ColorPair)
def get_franchise_colors(
    franchise_id: str,
    season_id: str | None = Query(default=None),
    container: AppContainer = Depends(get_container),
) -> ColorPair:
    lib = container.get_library(force_scan=False)
    fr = next((f for f in lib.franchises if f.id == franchise_id), None)
    if fr is None:
        raise HTTPException(status_code=404, detail="Franchise not found")

    seasons_ordered = (
        [s for s in fr.seasons if s.id == season_id] + [s for s in fr.seasons if s.id != season_id]
        if season_id
        else fr.seasons
    )

    logo_path = next((s.artwork.logo_png for s in seasons_ordered if s.artwork.logo_png), None)
    if logo_path and Path(logo_path).is_file():
        return extract_colors_from_image(logo_path, is_logo=True)

    bg_path = next((s.artwork.background_jpg for s in seasons_ordered if s.artwork.background_jpg), None)
    if bg_path and Path(bg_path).is_file():
        return extract_colors_from_image(bg_path, is_logo=False)

    return ColorPair(
        fill_rgba=[255, 255, 255, 255],
        outline_rgba=[20, 20, 24, 255],
        swatches=[[255, 255, 255, 255], [20, 20, 24, 255]],
    )


@router.post("/render-png")
def render_cover_png(cover: CoverConfig) -> Response:
    png_bytes = render_disc_print_png(cover)
    filename = f"disc_{cover.disc_index}_120mm_{int(cover.inner_diameter_mm)}x{int(cover.outer_diameter_mm)}.png"
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class SaveCoverPngToCdRequest(BaseModel):
    cover: CoverConfig
    plan_id: str | None = None


@router.post("/save-png-to-cd")
def save_cover_png_to_cd(
    payload: SaveCoverPngToCdRequest,
    container: AppContainer = Depends(get_container),
) -> dict[str, object]:
    lib = container.get_library(force_scan=False)
    cover = payload.cover
    disc = None
    if payload.plan_id and payload.plan_id in container.recent_plans:
        disc = next(
            (d for d in container.recent_plans[payload.plan_id].discs if d.disc_index == cover.disc_index),
            None,
        )

    first_fid = cover.featured_franchise_ids[0] if cover.featured_franchise_ids else None
    if not first_fid and disc and disc.distinct_franchises:
        first_fid = disc.distinct_franchises[0]

    fr = next((f for f in lib.franchises if f.id == first_fid), None) if first_fid else None
    target_dir = resolve_franchise_lowest_dir(first_fid, lib, disc=disc) if first_fid else None
    if not fr or target_dir is None:
        raise HTTPException(status_code=404, detail="Target anime season folder not found")

    slug = sanitize_windows_filename(fr.primary_title, max_len=60)
    filename = f"{slug}_disc{cover.disc_index}_120mm.png"
    png_bytes = render_disc_print_png(cover)
    art_warnings: list[str] = []

    try:
        target = resolve_non_destructive_cd_target_any(
            container.get_allowed_anime_roots(),
            target_dir,
            filename,
        )
        if target is None:
            return {
                "saved_path": None,
                "extra_saved_paths": [],
                "warning": f"Folder '{target_dir}' is outside configured anime roots.",
            }
        if not target.exists():
            target.write_bytes(png_bytes)
        extra_paths = try_write_disc_artwork_to_cd(
            container=container,
            target_dir=target_dir,
            library=lib,
            disc=disc,
            cover=cover,
            warnings=art_warnings,
        )
        return {
            "saved_path": str(target),
            "extra_saved_paths": extra_paths,
            "warning": "; ".join(art_warnings) if art_warnings else None,
        }
    except OSError as exc:
        return {
            "saved_path": None,
            "extra_saved_paths": [],
            "warning": f"Mount appears read-only (:ro): {exc}",
        }
