from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.deps import AppContainer, get_container
from app.models.cover import ColorPair, CoverConfig
from app.models.planner import PlannedDisc
from app.services.color_extractor import extract_colors_from_image
from app.services.etdx_generator import build_default_cover_config

router = APIRouter(prefix="/api/covers", tags=["covers"])


class DefaultCoverRequest(BaseModel):
    disc: PlannedDisc | None = None
    plan_id: str | None = None
    disc_index: int | None = None
    template_override: str | None = None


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

    if payload.plan_id and payload.template_override is None:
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


@router.get("/colors/{franchise_id}", response_model=ColorPair)
def get_franchise_colors(
    franchise_id: str,
    container: AppContainer = Depends(get_container),
) -> ColorPair:
    lib = container.get_library(force_scan=False)
    fr = next((f for f in lib.franchises if f.id == franchise_id), None)
    if fr is None:
        raise HTTPException(status_code=404, detail="Franchise not found")

    logo_path = next((s.artwork.logo_png for s in fr.seasons if s.artwork.logo_png), None)
    if logo_path and Path(logo_path).is_file():
        return extract_colors_from_image(logo_path, is_logo=True)

    bg_path = next((s.artwork.background_jpg for s in fr.seasons if s.artwork.background_jpg), None)
    if bg_path and Path(bg_path).is_file():
        return extract_colors_from_image(bg_path, is_logo=False)

    return ColorPair(
        fill_rgba=[255, 255, 255, 255],
        outline_rgba=[20, 20, 24, 255],
        swatches=[[255, 255, 255, 255], [20, 20, 24, 255]],
    )
