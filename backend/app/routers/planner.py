from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.config import MediaType
from app.deps import AppContainer, get_container
from app.models.planner import BurnPlan, ComboSuggestion, RecommendedCompilation
from app.services.planner import compute_burn_plan, recommend_content_for_discs, suggest_combos

router = APIRouter(prefix="/api/plan", tags=["planner"])


class ComputePlanRequest(BaseModel):
    selected_season_ids: list[str] = Field(default_factory=list)
    discs: list[MediaType] = Field(default_factory=lambda: ["DVD"])
    lock_franchise_order: bool = False
    franchise_order_override: list[str] | None = None
    forced_breaks: list[str] | None = None
    excluded_episode_ids: list[str] = Field(default_factory=list)


class SuggestCombosRequest(BaseModel):
    selected_season_ids: list[str] = Field(default_factory=list)
    excluded_episode_ids: list[str] = Field(default_factory=list)


class RecommendContentRequest(BaseModel):
    discs: list[MediaType] = Field(default_factory=lambda: ["DVD"])
    selected_season_ids: list[str] = Field(default_factory=list)
    allow_partial_franchise_seasons: bool = False
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=4, ge=1, le=50)
    excluded_episode_ids: list[str] = Field(default_factory=list)


@router.post("/compute", response_model=BurnPlan)
def compute_plan(
    payload: ComputePlanRequest,
    container: AppContainer = Depends(get_container),
) -> BurnPlan:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()
    plan = compute_burn_plan(
        library=lib,
        selected_season_ids=payload.selected_season_ids,
        discs=payload.discs,
        settings=settings,
        lock_franchise_order=payload.lock_franchise_order,
        franchise_order_override=payload.franchise_order_override,
        forced_breaks=payload.forced_breaks,
        excluded_episode_ids=payload.excluded_episode_ids,
    )
    container.recent_plans[plan.plan_id] = plan
    # Keep bounded memory of recent plans
    if len(container.recent_plans) > 25:
        oldest = next(iter(container.recent_plans))
        container.recent_plans.pop(oldest, None)
    return plan


@router.post("/suggest-combos", response_model=list[ComboSuggestion])
def suggest_disc_combos(
    payload: SuggestCombosRequest,
    container: AppContainer = Depends(get_container),
) -> list[ComboSuggestion]:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()
    return suggest_combos(
        lib,
        payload.selected_season_ids,
        settings,
        excluded_episode_ids=payload.excluded_episode_ids,
    )


@router.post("/recommend-content", response_model=list[RecommendedCompilation])
def recommend_disc_content(
    payload: RecommendContentRequest,
    container: AppContainer = Depends(get_container),
) -> list[RecommendedCompilation]:
    lib = container.get_library(force_scan=False)
    settings = container.store.get_settings()
    return recommend_content_for_discs(
        library=lib,
        discs=payload.discs,
        settings=settings,
        already_selected_season_ids=payload.selected_season_ids,
        allow_partial_franchise_seasons=payload.allow_partial_franchise_seasons,
        limit=payload.limit,
        offset=payload.offset,
        excluded_episode_ids=payload.excluded_episode_ids,
    )
