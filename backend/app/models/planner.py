from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.config import MediaType
from app.models.library import EpisodeItem


class DiscSegment(BaseModel):
    franchise_id: str
    franchise_name: str
    season_id: str
    season_folder_name: str
    season_relative_dir: str
    season_container_dir: str
    source_container_root: str = ""
    source_windows_root: str = ""
    season_mtime: str
    season_number: int
    kind: Literal["season", "movie", "ova", "special"]
    episodes: list[EpisodeItem] = Field(default_factory=list)
    segment_size_bytes: int
    is_partial_season: bool = False
    ep_start: float
    ep_end: float
    is_uncensored: bool = False


class PlannedDisc(BaseModel):
    disc_index: int
    media_type: MediaType
    usable_capacity_bytes: int
    used_bytes: int
    remaining_bytes: int
    fill_percent: float
    segments: list[DiscSegment] = Field(default_factory=list)
    distinct_franchises: list[str] = Field(default_factory=list)
    suggested_label_text: dict[str, str | None] = Field(default_factory=dict)
    has_uncensored: bool = False
    proposed_disc_name: str = ""
    custom_disc_name: str | None = None


class UnselectedSuggestion(BaseModel):
    target_type: Literal["franchise", "season"]
    target_id: str
    title: str
    size_bytes: int
    fit_ratio_percent: float


class ComboSuggestion(BaseModel):
    discs: list[MediaType]
    label: str
    total_capacity_bytes: int
    fill_percent: float
    waste_bytes: int
    fits_all: bool


class RecommendedCompilation(BaseModel):
    id: str
    title: str
    selected_season_ids: list[str] = Field(default_factory=list)
    added_season_ids: list[str] = Field(default_factory=list)
    franchise_names: list[str] = Field(default_factory=list)
    total_bytes: int
    added_bytes: int
    total_capacity_bytes: int
    fill_percent: float
    remaining_bytes: int
    disc_count_used: int
    strategy: Literal["max_fill", "top_up", "clean_cover", "compact_pack"]
    notes: list[str] = Field(default_factory=list)


class LongPathRenameCandidate(BaseModel):
    episode_id: str
    season_id: str
    franchise_id: str
    franchise_title: str
    disc_index: int
    current_filename: str
    current_windows_path: str
    current_path_length: int
    proposed_filename: str
    proposed_windows_path: str
    proposed_path_length: int
    max_allowed_length: int = 259
    can_auto_shorten: bool = True
    reason: str | None = None


class BurnPlan(BaseModel):
    plan_id: str
    discs: list[PlannedDisc] = Field(default_factory=list)
    overflow_episodes: list[EpisodeItem] = Field(default_factory=list)
    total_capacity_bytes: int = 0
    total_selected_bytes: int = 0
    total_allocated_bytes: int = 0
    total_remaining_bytes: int = 0
    last_disc_remaining_bytes: int = 0
    overflow_bytes: int = 0
    rest_of_library_bytes: int = 0
    partial_franchise_remaining_bytes: dict[str, int] = Field(default_factory=dict)
    unselected_fitting_suggestions: list[UnselectedSuggestion] = Field(default_factory=list)
    fitting_franchise_ids: list[str] = Field(default_factory=list)
    fitting_season_ids: list[str] = Field(default_factory=list)
    long_path_issues: list[LongPathRenameCandidate] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
